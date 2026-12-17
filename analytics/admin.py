from django.contrib import admin

from .models import VisitSession


@admin.register(VisitSession)
class VisitSessionAdmin(admin.ModelAdmin):
    """Raw visits, read-only. The dashboard is at /admin/analytics/."""

    list_display = ("started_at", "ip_address", "landing_path", "pageviews", "device", "browser", "os", "country", "referrer_host", "is_new_visitor", "signed_in")
    list_filter = ("device", "browser", "os", "country", "is_new_visitor", "signed_in", "started_at")
    search_fields = ("ip_address", "landing_path", "current_path", "referrer_host", "utm_source")
    date_hierarchy = "started_at"
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
