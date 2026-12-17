"""
First-party, cookie-free site analytics.

The storefront sends a page view on every navigation and a heartbeat every ~30 s while the
tab is visible. A visitor id lives in the browser's localStorage (random, no personal data);
a session id lives in sessionStorage and rolls over after 30 minutes of inactivity.
The visitor's IP address is kept per visit (shown to staff on the analytics page); the
country comes from Cloudflare's CF-IPCountry header.
"""
from django.db import models


class VisitSession(models.Model):
    session_id = models.CharField(max_length=64, unique=True)
    visitor_id = models.CharField(max_length=64, db_index=True)
    is_new_visitor = models.BooleanField(default=False)

    started_at = models.DateTimeField(db_index=True)
    last_seen = models.DateTimeField(db_index=True)

    landing_path = models.CharField(max_length=300, blank=True)
    current_path = models.CharField(max_length=300, blank=True)
    referrer_host = models.CharField(max_length=200, blank=True, db_index=True)
    utm_source = models.CharField(max_length=100, blank=True)

    device = models.CharField(max_length=20, blank=True, db_index=True)  # mobile / tablet / desktop
    browser = models.CharField(max_length=40, blank=True)
    os = models.CharField(max_length=40, blank=True)
    country = models.CharField(max_length=2, blank=True, db_index=True)  # ISO 3166-1 alpha-2
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)

    pageviews = models.PositiveIntegerField(default=0)
    signed_in = models.BooleanField(default=False)

    class Meta:
        ordering = ("-last_seen",)
        verbose_name = "visit"
        verbose_name_plural = "visits"

    def __str__(self):
        return f"{self.device or 'device'} · {self.browser or 'browser'} · {self.landing_path or '/'}"

    @property
    def duration_seconds(self) -> int:
        return max(0, int((self.last_seen - self.started_at).total_seconds()))


class PageView(models.Model):
    session = models.ForeignKey(VisitSession, on_delete=models.CASCADE, related_name="views")
    path = models.CharField(max_length=300, db_index=True)
    title = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["created_at", "path"])]

    def __str__(self):
        return self.path
