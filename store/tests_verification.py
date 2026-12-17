from types import SimpleNamespace
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from rest_framework import exceptions

from kbee import authentication
from store.auth_views import verification_url

FIREBASE_LINK = "https://kbee-computers-63bc2.firebaseapp.com/__/auth/action?mode=verifyEmail&oobCode=ABC123&apiKey=k&lang=en"


def fb_user(verified=False, providers=("password",), disabled=False, name="Ama Mensah"):
    return SimpleNamespace(email_verified=verified, disabled=disabled, display_name=name,
                           provider_data=[SimpleNamespace(provider_id=p) for p in providers])


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", FRONTEND_BASE_URL="https://kbeecomputersgh.com")
class SendVerificationTests(TestCase):
    url = "/api/auth/send-verification/"

    def setUp(self):
        cache.clear()
        self.ready = mock.patch("store.auth_views.firebase_app_ready", return_value=True)
        self.ready.start()
        self.addCleanup(self.ready.stop)

    def post(self, email):
        return self.client.post(self.url, {"email": email}, content_type="application/json")

    def test_link_points_at_our_site(self):
        self.assertEqual(
            verification_url(FIREBASE_LINK, "ama@example.com"),
            "https://kbeecomputersgh.com/auth/action?mode=verifyEmail&oobCode=ABC123&email=ama%40example.com",
        )

    @mock.patch("firebase_admin.auth.generate_email_verification_link", return_value=FIREBASE_LINK)
    @mock.patch("firebase_admin.auth.get_user_by_email")
    def test_unverified_password_account_gets_branded_email_once_a_minute(self, get_user, _link):
        get_user.return_value = fb_user()
        r = self.post("Ama@Example.com")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ["ama@example.com"])
        self.assertIn("Verify your email", sent.subject)
        html = sent.alternatives[0][0]
        self.assertIn("https://kbeecomputersgh.com/auth/action?mode=verifyEmail&amp;oobCode=ABC123", html)
        self.assertIn("Hi Ama,", html)
        self.assertIn("Verify my email", html)

        self.assertEqual(self.post("ama@example.com").status_code, 429)  # too soon
        self.assertEqual(len(mail.outbox), 1)

    @mock.patch("firebase_admin.auth.generate_email_verification_link", return_value=FIREBASE_LINK)
    @mock.patch("firebase_admin.auth.get_user_by_email")
    def test_no_email_for_verified_google_or_missing_accounts(self, get_user, _link):
        from firebase_admin import auth as fa

        for user in (fb_user(verified=True), fb_user(providers=("google.com",)), fb_user(disabled=True)):
            cache.clear()
            get_user.return_value = user
            self.assertEqual(self.post("ama@example.com").status_code, 200)
        cache.clear()
        get_user.side_effect = fa.UserNotFoundError("nope")
        r = self.post("nobody@example.com")
        self.assertEqual(r.status_code, 200)  # same answer: doesn't reveal accounts
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_email(self):
        self.assertEqual(self.post("not-an-email").status_code, 400)


class UnverifiedPasswordLoginTests(TestCase):
    def claims(self, provider, verified):
        return {"uid": "u1", "email": "ama@example.com", "email_verified": verified, "firebase": {"sign_in_provider": provider}}

    def check(self, claims):
        req = RequestFactory().get("/", HTTP_AUTHORIZATION="Bearer token")
        with mock.patch.object(authentication, "firebase_app_ready", return_value=True), \
             mock.patch.object(authentication.firebase_auth, "verify_id_token", return_value=claims):
            return authentication.verified_firebase_claims(req)

    def test_unverified_password_account_is_refused(self):
        with self.assertRaises(exceptions.AuthenticationFailed) as ctx:
            self.check(self.claims("password", False))
        self.assertEqual(ctx.exception.detail["code"], "email_not_verified")

    def test_verified_password_and_google_accounts_pass(self):
        self.assertEqual(self.check(self.claims("password", True))["uid"], "u1")
        self.assertEqual(self.check(self.claims("google.com", True))["uid"], "u1")


RESET_LINK = "https://kbee-computers-63bc2.firebaseapp.com/__/auth/action?mode=resetPassword&oobCode=RST999&apiKey=k&lang=en"


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", FRONTEND_BASE_URL="https://kbeecomputersgh.com")
class SendPasswordResetTests(TestCase):
    url = "/api/auth/send-password-reset/"

    def setUp(self):
        cache.clear()
        p = mock.patch("store.auth_views.firebase_app_ready", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def post(self, email):
        return self.client.post(self.url, {"email": email}, content_type="application/json")

    @mock.patch("firebase_admin.auth.generate_password_reset_link", return_value=RESET_LINK)
    @mock.patch("firebase_admin.auth.get_user_by_email")
    def test_password_account_gets_branded_reset_link_to_our_site(self, get_user, _link):
        get_user.return_value = fb_user(verified=True)
        self.assertEqual(self.post("ama@example.com").status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("Reset your password", mail.outbox[0].subject)
        self.assertIn("https://kbeecomputersgh.com/auth/action?mode=resetPassword&amp;oobCode=RST999", html)
        self.assertIn("Reset my password", html)
        self.assertEqual(self.post("ama@example.com").status_code, 429)

    @mock.patch("firebase_admin.auth.generate_password_reset_link")
    @mock.patch("firebase_admin.auth.get_user_by_email")
    def test_google_only_account_is_told_to_use_google(self, get_user, gen):
        get_user.return_value = fb_user(verified=True, providers=("google.com",))
        self.assertEqual(self.post("ama@example.com").status_code, 200)
        gen.assert_not_called()
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("You sign in with Google", html)
        self.assertIn("https://kbeecomputersgh.com/signin", html)

    @mock.patch("firebase_admin.auth.get_user_by_email")
    def test_unknown_email_same_answer_no_mail(self, get_user):
        from firebase_admin import auth as fa

        get_user.side_effect = fa.UserNotFoundError("nope")
        r = self.post("nobody@example.com")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
