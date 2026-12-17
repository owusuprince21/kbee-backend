from django.contrib import admin
from django.contrib.auth import logout
from django.conf import settings
from django.shortcuts import redirect
from django.urls import path, include
from django.conf.urls.static import static
from django_otp.admin import OTPAdminSite
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView  # optional but recommended
from .admin_audit import record as record_admin_event
from .admin_auth import admin_login
from .status import health_check, index_page
from analytics.dashboard import analytics_live, analytics_view
from analytics.views import collect as analytics_collect

admin.site.__class__ = OTPAdminSite


def admin_logout_compat(request):
    if request.user.is_authenticated and request.user.is_staff:
        record_admin_event(request, "signed_out", request.user)
    logout(request)
    return redirect("admin:login")


urlpatterns = [
    path("", index_page, name="index"),
    path("admin/login/", admin_login, name="admin-login"),
    path("admin/logout/", admin_logout_compat, name="admin-logout-compat"),
    path("admin/analytics/", admin.site.admin_view(analytics_view), name="admin-analytics"),
    path("admin/analytics/live/", admin.site.admin_view(analytics_live), name="admin-analytics-live"),
    path("admin/", admin.site.urls),
    path("api/analytics/collect/", analytics_collect, name="analytics-collect"),
    path("api/health/", health_check, name="health-check"),
    path("", include("store.urls")),  # <-- app routes
]

if settings.ENABLE_API_DOCS:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
        path("api/schema/swagger-ui/", SpectacularSwaggerView.as_view(url_name="schema"), name="schema-swagger-ui"),
    ]

if settings.DEBUG and settings.MEDIA_STORAGE == "local":
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
