import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from .dashboard import analytics_view, build
from .models import PageView, VisitSession
from .ua import parse

CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
SAFARI_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15"
EDGE_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 Edg/124.0"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


class UserAgentTests(TestCase):
    def test_parsing(self):
        self.assertEqual(parse(CHROME_ANDROID), {"device": "mobile", "browser": "Chrome", "os": "Android"})
        self.assertEqual(parse(SAFARI_MAC), {"device": "desktop", "browser": "Safari", "os": "macOS"})
        self.assertEqual(parse(EDGE_WIN), {"device": "desktop", "browser": "Edge", "os": "Windows"})
        self.assertEqual(parse(IPHONE), {"device": "mobile", "browser": "Safari", "os": "iOS"})
        self.assertEqual(parse(SAFARI_MAC, 820)["device"], "tablet")  # iPadOS pretends to be a Mac


@override_settings(ANALYTICS_INGEST_KEY="", ANALYTICS_OWN_HOSTS=["kbeecomputersgh.com"])
class CollectTests(TestCase):
    url = "/api/analytics/collect/"

    def send(self, payload, ua=CHROME_ANDROID, **headers):
        return self.client.post(self.url, json.dumps(payload), content_type="application/json", HTTP_USER_AGENT=ua, **headers)

    def pv(self, path="/", sid="sess-000001", vid="visitor-0001", **extra):
        return self.send({"t": "pv", "vid": vid, "sid": sid, "path": path, **extra}, HTTP_X_COUNTRY="GH")

    def test_pageviews_and_heartbeat_build_one_session(self):
        self.assertEqual(self.pv("/", ref="https://www.google.com/search?q=kbee", w=390).status_code, 204)
        self.pv("/product/dell-xps-15?utm=x")
        s = VisitSession.objects.get()
        self.assertEqual((s.pageviews, s.device, s.browser, s.os, s.country), (2, "mobile", "Chrome", "Android", "GH"))
        self.assertEqual(s.referrer_host, "google.com")
        self.assertEqual(s.landing_path, "/")
        self.assertEqual(s.current_path, "/product/dell-xps-15")  # query dropped
        self.assertTrue(s.is_new_visitor)

        r = self.send({"t": "ping", "vid": "visitor-0001", "sid": "sess-000001", "path": "/cart"})
        self.assertEqual(r.status_code, 204)
        s.refresh_from_db()
        self.assertEqual((s.pageviews, s.current_path), (2, "/cart"))
        self.assertEqual(PageView.objects.count(), 2)

    def test_internal_referrer_search_query_and_returning_visitor(self):
        self.pv("/search?q=hp&page=2", ref="https://kbeecomputersgh.com/shop")
        self.pv("/", sid="sess-000002")  # same visitor, new session
        first, second = VisitSession.objects.order_by("started_at")
        self.assertEqual(first.referrer_host, "")
        self.assertEqual(first.landing_path, "/search?q=hp")
        self.assertFalse(second.is_new_visitor)

    def test_rejects_bots_bad_ids_and_unknown_pings(self):
        self.assertEqual(self.send({"t": "pv", "vid": "visitor-0001", "sid": "sess-000001", "path": "/"}, ua=GOOGLEBOT).status_code, 204)
        self.assertEqual(self.send({"t": "pv", "vid": "x", "sid": "sess-000001"}).status_code, 400)
        self.assertEqual(self.send({"t": "nope", "vid": "visitor-0001", "sid": "sess-000001"}).status_code, 400)
        self.assertEqual(self.send({"t": "ping", "vid": "visitor-0001", "sid": "sess-unknown1"}).status_code, 204)
        self.assertEqual(self.client.post(self.url, "not json", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertFalse(VisitSession.objects.exists())

    def test_ip_address_from_relay_header_or_connection(self):
        self.send({"t": "pv", "vid": "visitor-0001", "sid": "sess-000001", "path": "/"}, HTTP_X_CLIENT_IP="41.66.200.17")
        self.send({"t": "pv", "vid": "visitor-0002", "sid": "sess-000002", "path": "/"}, HTTP_X_CLIENT_IP="2c0f:2a80::1")
        self.send({"t": "pv", "vid": "visitor-0003", "sid": "sess-000003", "path": "/"}, HTTP_X_CLIENT_IP="not-an-ip")
        ips = dict(VisitSession.objects.values_list("session_id", "ip_address"))
        self.assertEqual(ips["sess-000001"], "41.66.200.17")
        self.assertEqual(ips["sess-000002"], "2c0f:2a80::1")
        self.assertEqual(ips["sess-000003"], "127.0.0.1")  # invalid header: connecting address

    @override_settings(ANALYTICS_INGEST_KEY="s3cret")
    def test_ingest_key_required_when_configured(self):
        self.assertEqual(self.pv().status_code, 403)
        r = self.send({"t": "pv", "vid": "visitor-0001", "sid": "sess-000001", "path": "/"}, HTTP_X_ANALYTICS_KEY="s3cret")
        self.assertEqual(r.status_code, 204)


class DashboardTests(TestCase):
    def setUp(self):
        now = timezone.now()
        for i, (dev, br, osn, cc) in enumerate([("mobile", "Chrome", "Android", "GH"), ("desktop", "Edge", "Windows", "GH"), ("mobile", "Safari", "iOS", "NG")]):
            s = VisitSession.objects.create(session_id=f"s{i}", visitor_id=f"v{i}", is_new_visitor=True, started_at=now - timedelta(minutes=10),
                                            last_seen=now - timedelta(minutes=1 if i < 2 else 30), landing_path="/", current_path="/shop",
                                            device=dev, browser=br, os=osn, country=cc, pageviews=2, ip_address=f"10.0.0.{i + 5}")
            PageView.objects.create(session=s, path="/", created_at=now - timedelta(minutes=10))
            PageView.objects.create(session=s, path="/shop", created_at=now - timedelta(minutes=5))

    def test_numbers(self):
        a = build(1)
        self.assertEqual(a["live"]["active"], 2)  # third visitor left 30 min ago
        self.assertEqual({x["ip_address"] for x in a["live"]["sessions"]}, {"10.0.0.5", "10.0.0.6"})
        self.assertEqual(len(a["recent"]), 3)
        self.assertEqual(a["today"], {"visitors": 3, "visits": 3, "pageviews": 6, "new": 3})
        self.assertEqual([d["key"] for d in a["devices"]], ["mobile", "desktop"])
        self.assertEqual(a["countries"][0]["key"], "GH")
        self.assertEqual({p["path"] for p in a["top_pages"]}, {"/", "/shop"})
        self.assertTrue(a["chart"]["has_data"])
        self.assertTrue(build(30)["chart"]["has_data"])

    def test_page_renders_for_staff_with_permission(self):
        from django.conf import settings

        storages = {**settings.STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
        with self.settings(STORAGES=storages):
            self._render()

    def _render(self):
        user = get_user_model().objects.create_superuser("boss", "boss@example.com", "pw-123456789")
        user.is_verified = lambda: True  # the admin requires a verified two-factor session
        req = RequestFactory().get("/admin/analytics/?range=7")
        req.user = user
        res = analytics_view(req)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Active right now", res.content)
        self.assertIn(b"Operating systems", res.content)
        self.assertIn(b"Recent visits", res.content)
        self.assertIn(b"10.0.0.7", res.content)

    def test_page_forbidden_without_permission(self):
        from django.core.exceptions import PermissionDenied

        user = get_user_model().objects.create_user("clerk", "c@example.com", "pw-123456789", is_staff=True)
        req = RequestFactory().get("/admin/analytics/")
        req.user = user
        with self.assertRaises(PermissionDenied):
            analytics_view(req)
