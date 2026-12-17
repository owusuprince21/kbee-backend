from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from store.models import AdminSignInEvent, StaffSecurity

User = get_user_model()
PLAIN_STATIC = {**settings.STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
LOGIN = "/admin/login/"


def code(device):
    return str(totp(device.bin_key, step=device.step, t0=device.t0, digits=device.digits)).zfill(device.digits)


@override_settings(STORAGES=PLAIN_STATIC)
class FirstSignInTests(TestCase):
    def setUp(self):
        self.temp = "Temp-pass-2026!"
        self.user = User.objects.create_user("kofi", "kofi@example.com", self.temp, is_staff=True)

    def password_step(self, password=None):
        return self.client.post(LOGIN, {"username": "kofi", "password": password or self.temp})

    def test_new_admin_is_flagged(self):
        self.assertTrue(StaffSecurity.must_change(self.user))
        customer = User.objects.create_user("ama", "ama@example.com", "x")
        self.assertFalse(StaffSecurity.objects.filter(user=customer).exists())
        customer.is_staff = True  # promoted later: flagged too
        customer.save()
        self.assertTrue(StaffSecurity.must_change(customer))

    def test_full_first_sign_in_password_then_authenticator(self):
        r = self.password_step()
        self.assertContains(r, "Choose your own password")
        self.assertContains(r, "Step 1 of 2")

        # can't skip ahead to the code step
        r = self.client.post(LOGIN, {"stage": "otp", "otp_token": "123456"})
        self.assertContains(r, "Choose your own password")

        # same as temporary / mismatch are refused
        r = self.client.post(LOGIN, {"stage": "password", "new_password1": self.temp, "new_password2": self.temp})
        self.assertContains(r, "different from the temporary one")
        r = self.client.post(LOGIN, {"stage": "password", "new_password1": "Brand-new-Pass-77", "new_password2": "other-Pass-77"})
        self.assertContains(r, "Choose your own password")
        self.assertTrue(StaffSecurity.must_change(self.user))

        r = self.client.post(LOGIN, {"stage": "password", "new_password1": "Brand-new-Pass-77", "new_password2": "Brand-new-Pass-77"})
        self.assertContains(r, "Secure your account")  # authenticator QR setup
        self.assertContains(r, "Step 2 of 2")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Brand-new-Pass-77"))
        self.assertFalse(StaffSecurity.must_change(self.user))
        self.assertIsNotNone(self.user.staff_security.password_changed_at)

        # not in yet: the dashboard still needs the code
        self.assertEqual(self.client.get("/admin/").status_code, 302)

        device = TOTPDevice.objects.get(user=self.user)
        self.assertEqual(self.client.post(LOGIN, {"stage": "otp", "otp_token": "000000"}).status_code, 200)
        device.refresh_from_db()
        device.throttle_reset()  # the library makes you wait after a wrong code; skip the wait in tests
        r = self.client.post(LOGIN, {"stage": "otp", "otp_token": code(device)})
        self.assertEqual(r.status_code, 302)
        device.refresh_from_db()
        self.assertTrue(device.confirmed)

        kinds = list(AdminSignInEvent.objects.order_by("created_at", "id").values_list("kind", flat=True))
        self.assertEqual(kinds, ["password_ok", "password_changed", "mfa_failed", "mfa_setup", "mfa_ok"])

        self.client.get("/admin/logout/")
        self.assertEqual(AdminSignInEvent.objects.first().kind, "signed_out")

    def test_existing_admin_goes_straight_to_code(self):
        StaffSecurity.objects.filter(user=self.user).update(must_change_password=False)
        TOTPDevice.objects.create(user=self.user, name="x", confirmed=True)
        r = self.password_step()
        self.assertContains(r, "Verify it")
        self.assertNotContains(r, "Choose your own password")

    def test_wrong_password_is_logged(self):
        self.client.post(LOGIN, {"username": "kofi", "password": "nope"})
        e = AdminSignInEvent.objects.get()
        self.assertEqual((e.kind, e.username, e.user), ("password_failed", "kofi", None))


@override_settings(STORAGES=PLAIN_STATIC)
class AdminScreensTests(TestCase):
    def setUp(self):
        self.boss = User.objects.create_superuser("boss", "boss@example.com", "Boss-pass-2026!")
        StaffSecurity.objects.filter(user=self.boss).update(must_change_password=False)
        device = TOTPDevice.objects.create(user=self.boss, name="x", confirmed=True)
        self.client.force_login(self.boss)
        session = self.client.session
        session["otp_device_id"] = device.persistent_id
        session.save()
        self.staff = User.objects.create_user("efua", "efua@example.com", "Efua-pass-2026!", is_staff=True)
        StaffSecurity.objects.filter(user=self.staff).update(must_change_password=False)

    def test_password_set_by_another_admin_is_temporary(self):
        r = self.client.post(f"/admin/auth/user/{self.staff.pk}/password/",
                             {"password1": "Reset-by-boss-99", "password2": "Reset-by-boss-99", "usable_password": "true"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context.get("form").errors)
        self.assertTrue(StaffSecurity.must_change(self.staff))

    def test_users_list_shows_two_step_and_password_status(self):
        r = self.client.get("/admin/auth/user/?is_staff__exact=1")
        self.assertContains(r, "Two-step (authenticator)")
        self.assertContains(r, "Not set up")  # efua has no authenticator yet
        self.assertContains(r, "Set up")
        r = self.client.get("/admin/auth/user/?two_step=off")
        self.assertEqual([u.username for u in r.context["cl"].result_list], ["efua"])

    def test_logs_render(self):
        AdminSignInEvent.objects.create(username="efua", kind="password_failed", ip_address="41.66.1.2", user_agent="Mozilla/5.0 (Windows NT 10.0) Chrome/124.0")
        r = self.client.get("/admin/store/adminsigninevent/")
        self.assertContains(r, "Wrong username or password")
        self.assertContains(r, "41.66.1.2")
        self.assertContains(r, "Chrome · Windows")
        LogEntry.objects.log_actions(user_id=self.boss.pk, queryset=[self.staff], action_flag=2, change_message="Changed email.") if hasattr(LogEntry.objects, "log_actions") else None
        r = self.client.get("/admin/admin/logentry/")
        self.assertEqual(r.status_code, 200)
