# kbee/settings.py
import os
from pathlib import Path
from datetime import timedelta

import certifi
import dj_database_url
from decouple import config
from django.core.exceptions import ImproperlyConfigured
from corsheaders.defaults import default_headers, default_methods

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}

# -----------------------------------------------------------------------------
# Core
# -----------------------------------------------------------------------------
SECRET_KEY = config("SECRET_KEY", default="django-insecure-change-this-in-production")
DEBUG = config("DJANGO_DEBUG", default=config("DEBUG", default=True), cast=env_bool)
IS_PRODUCTION = not DEBUG

def _host_only(value: str) -> str:
    """'https://api.example.com/' or '"api.example.com:443"' -> 'api.example.com'."""
    v = value.strip().strip("\"'").strip()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if v.count(":") == 1:  # drop port, keep IPv6 literals untouched
        v = v.split(":", 1)[0]
    return v.lower()


ALLOWED_HOSTS = [
    h for h in (_host_only(x) for x in config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")) if h
]
# The backend's own public host (from SITE_BASE_URL) is always allowed.
_site_host = _host_only(config("SITE_BASE_URL", default=""))
if _site_host and _site_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_site_host)

if IS_PRODUCTION and SECRET_KEY == "django-insecure-change-this-in-production":
    raise ImproperlyConfigured("SECRET_KEY must be set in production.")

# -----------------------------------------------------------------------------
# Applications
# -----------------------------------------------------------------------------
INSTALLED_APPS = [
    # Admin UI
    "jazzmin",

    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party
    "axes",
    "corsheaders",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "storages",

    # Local
    "store.apps.StoreConfig",
    "analytics.apps.AnalyticsConfig",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "axes.middleware.AxesMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

ROOT_URLCONF = "kbee.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "kbee.context_processors.brand",
            ],
        },
    }
]

WSGI_APPLICATION = "kbee.wsgi.application"

# -----------------------------------------------------------------------------
# Database
# -----------------------------------------------------------------------------
DATABASE_URL = config("DATABASE_URL", default="")
# Managed hosts (Render) need SSL; a Postgres on the same Docker network
# (e.g. Dokploy internal DB) usually does not support it -> set False there.
DATABASE_SSL_REQUIRE = config("DATABASE_SSL_REQUIRE", default=IS_PRODUCTION, cast=env_bool)
if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=config("DATABASE_CONN_MAX_AGE", default=600, cast=int),
            conn_health_checks=True,
            ssl_require=DATABASE_SSL_REQUIRE,
        )
    }
else:
    if IS_PRODUCTION:
        raise ImproperlyConfigured("DATABASE_URL must be set in production.")
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# -----------------------------------------------------------------------------
# Static & Media
# -----------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "assets"]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# MEDIA_STORAGE=s3     -> S3-compatible bucket (Dokploy S3 destination, MinIO, R2, AWS...)
# MEDIA_STORAGE=local  -> files on disk under MEDIA_ROOT (development only)
MEDIA_STORAGE = config("MEDIA_STORAGE", default="local" if DEBUG else "s3").strip().lower()

if MEDIA_STORAGE == "s3":
    # Works with Cloudflare R2 (and any S3-compatible service).
    # R2: AWS_S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com, AWS_S3_REGION_NAME=auto
    _s3_required = {
        "AWS_ACCESS_KEY_ID": config("AWS_ACCESS_KEY_ID", default=""),
        "AWS_SECRET_ACCESS_KEY": config("AWS_SECRET_ACCESS_KEY", default=""),
        "AWS_STORAGE_BUCKET_NAME": config("AWS_STORAGE_BUCKET_NAME", default=""),
    }
    _missing = [k for k, v in _s3_required.items() if not v]
    if _missing:
        raise ImproperlyConfigured(f"MEDIA_STORAGE=s3 needs: {', '.join(_missing)}")

    def _normalize_s3_endpoint(raw: str) -> str | None:
        """Keep only scheme://host[:port]. Cloudflare shows the S3 API URL with the bucket
        appended (https://<ACCOUNT_ID>.r2.cloudflarestorage.com/<bucket>); with that path,
        every key would get the bucket name prefixed (kbee-media/media/...) and files for
        other buckets would land inside this one."""
        from urllib.parse import urlsplit

        raw = (raw or "").strip()
        if not raw:
            return None
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return raw.rstrip("/")
        return f"{parts.scheme}://{parts.netloc}"

    _endpoint = _normalize_s3_endpoint(config("AWS_S3_ENDPOINT_URL", default=""))
    _is_r2 = bool(_endpoint and "r2.cloudflarestorage.com" in _endpoint)
    _public_domain = config("AWS_S3_CUSTOM_DOMAIN", default="").strip().strip("/")
    for _prefix in ("https://", "http://"):
        if _public_domain.startswith(_prefix):
            _public_domain = _public_domain[len(_prefix):]
    # R2 never serves anonymous reads from the S3 API endpoint: public files
    # must be reached through the bucket's custom domain (or r2.dev URL).
    if _is_r2 and not _public_domain:
        raise ImproperlyConfigured(
            "Cloudflare R2 needs AWS_S3_CUSTOM_DOMAIN: the custom domain (or pub-xxx.r2.dev host) "
            "connected to the public media bucket."
        )

    # boto3 >= 1.36 adds CRC checksums to every upload; only send them when
    # required, for compatibility with R2 and other S3-compatible services.
    os.environ.setdefault("AWS_REQUEST_CHECKSUM_CALCULATION", "when_required")
    os.environ.setdefault("AWS_RESPONSE_CHECKSUM_VALIDATION", "when_required")

    _s3_common = {
        "access_key": _s3_required["AWS_ACCESS_KEY_ID"],
        "secret_key": _s3_required["AWS_SECRET_ACCESS_KEY"],
        "endpoint_url": _endpoint,
        "region_name": config("AWS_S3_REGION_NAME", default="auto" if _is_r2 else "us-east-1"),
        "addressing_style": config("AWS_S3_ADDRESSING_STYLE", default="path"),
        "signature_version": "s3v4",
        "default_acl": None,  # R2 and many S3-compatible services do not support ACLs
        "file_overwrite": False,
    }
    STORAGES_DEFAULT = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            **_s3_common,
            "bucket_name": _s3_required["AWS_STORAGE_BUCKET_NAME"],
            "location": config("AWS_MEDIA_LOCATION", default="media"),
            # Public catalog images: plain, cacheable URLs on the public domain.
            "querystring_auth": False,
            "custom_domain": _public_domain or None,
            "object_parameters": {"CacheControl": "public, max-age=31536000, immutable"},
        },
    }
    # Receipts contain customer data. On R2 public access is bucket-wide, so
    # they must live in a separate bucket with public access disabled.
    _private_bucket = config("AWS_PRIVATE_BUCKET_NAME", default="")
    if _is_r2 and not _private_bucket:
        raise ImproperlyConfigured(
            "Cloudflare R2 needs AWS_PRIVATE_BUCKET_NAME: a second bucket WITHOUT public access, "
            "for order receipts (R2 public access exposes the whole bucket)."
        )
    if _private_bucket and _private_bucket == _s3_required["AWS_STORAGE_BUCKET_NAME"] and _is_r2:
        raise ImproperlyConfigured("AWS_PRIVATE_BUCKET_NAME must differ from the public media bucket on R2.")
    STORAGES_PRIVATE = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            **_s3_common,
            "bucket_name": _private_bucket or _s3_required["AWS_STORAGE_BUCKET_NAME"],
            "location": config("AWS_PRIVATE_LOCATION", default="private"),
            # Signed URLs via the S3 API endpoint that expire.
            "querystring_auth": True,
            "querystring_expire": config("AWS_QUERYSTRING_EXPIRE", default=3600, cast=int),
            "custom_domain": None,
        },
    }
elif MEDIA_STORAGE == "local":
    STORAGES_DEFAULT = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": MEDIA_ROOT,
            # Absolute so the separate frontend can load the files.
            "base_url": config("MEDIA_BASE_URL", default=f"{config('SITE_BASE_URL', default='http://127.0.0.1:8000').rstrip('/')}{MEDIA_URL}"),
        },
    }
    STORAGES_PRIVATE = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": BASE_DIR / "private_media"},
    }
else:
    raise ImproperlyConfigured("MEDIA_STORAGE must be 's3' or 'local'.")

STORAGES = {
    "default": STORAGES_DEFAULT,
    "private": STORAGES_PRIVATE,
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# -----------------------------------------------------------------------------
# CORS / CSRF
# -----------------------------------------------------------------------------
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:3000,http://127.0.0.1:3000",
    cast=lambda v: [s.strip() for s in v.split(",") if s.strip()],
)
CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS",
    default="http://localhost:3000,http://127.0.0.1:3000",
    cast=lambda v: [s.strip() for s in v.split(",") if s.strip()],
)

CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-firebase-uid",
    "x-user-email",
    "x-user-name",
    "x-user-photo",
    "x-guest-id",
    "x-claim-order-codes",
]
CORS_ALLOW_METHODS = list(default_methods)
CORS_PREFLIGHT_MAX_AGE = 86400

# Firebase Admin credentials are read lazily by kbee.authentication when the
# first Firebase bearer token is verified. Accept the common env var names so
# local and deployed environments can use the same service-account JSON.
FIREBASE_CREDENTIALS = config(
    "FIREBASE_CREDENTIALS",
    default=config("FIREBASE_SERVICE_ACCOUNT_JSON", default=config("FIREBASE_CONFIG", default="")),
)
FIREBASE_CREDENTIALS_FILE = config(
    "FIREBASE_CREDENTIALS_FILE",
    default=config("GOOGLE_APPLICATION_CREDENTIALS", default=""),
)
if FIREBASE_CREDENTIALS:
    os.environ.setdefault("FIREBASE_CREDENTIALS", FIREBASE_CREDENTIALS)
if FIREBASE_CREDENTIALS_FILE:
    os.environ.setdefault("FIREBASE_CREDENTIALS_FILE", FIREBASE_CREDENTIALS_FILE)

# -----------------------------------------------------------------------------
# DRF / Filters / Schema
# -----------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "kbee.authentication.FirebaseAuthentication",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": config("DRF_THROTTLE_ANON", default="120/min"),
        "user": config("DRF_THROTTLE_USER", default="300/min"),
        "catalog": config("DRF_THROTTLE_CATALOG", default="240/min"),
        "write": config("DRF_THROTTLE_WRITE", default="30/min"),
        "cart": config("DRF_THROTTLE_CART", default="180/min"),
        "reviews": config("DRF_THROTTLE_REVIEWS", default="120/min"),
        "checkout": config("DRF_THROTTLE_CHECKOUT", default="10/min"),
        "payment": config("DRF_THROTTLE_PAYMENT", default="8/min"),
        "webhook": config("DRF_THROTTLE_WEBHOOK", default="120/min"),
    },
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "store.pagination.StandardPagination",
    "PAGE_SIZE": 20,

}

SPECTACULAR_SETTINGS = {
    "TITLE": "Kbee Computers API",
    "VERSION": "1.0.0",
}
ENABLE_API_DOCS = DEBUG or config("ENABLE_API_DOCS", default=False, cast=env_bool)
ALLOW_DEBUG_AUTH_HEADERS = config("ALLOW_DEBUG_AUTH_HEADERS", default=DEBUG, cast=env_bool)
if not ENABLE_API_DOCS:
    SILENCED_SYSTEM_CHECKS = ["drf_spectacular.W001", "drf_spectacular.W002"]

# -----------------------------------------------------------------------------
# JWT (Optional / Future)
# -----------------------------------------------------------------------------
# SIMPLE_JWT = {
#     "ACCESS_TOKEN_LIFETIME": timedelta(hours=1),
#     "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
# }

# -----------------------------------------------------------------------------
# Payments (Optional / Future)
# -----------------------------------------------------------------------------
PAYMENT_PROVIDER = "paystack"
PAYSTACK_SECRET_KEY = config("PAYSTACK_SECRET_KEY", default="")
PAYSTACK_PUBLIC_KEY = config("PAYSTACK_PUBLIC_KEY", default="")
PAYSTACK_WEBHOOK_SECRET = config("PAYSTACK_WEBHOOK_SECRET", default="", cast=str)
PAYSTACK_CURRENCY = config("PAYSTACK_CURRENCY", default="GHS")
PAYSTACK_ALLOWED_NETWORKS = config(
    "PAYSTACK_ALLOWED_NETWORKS",
    default="mtn,airteltigo,telecel",
    cast=lambda v: [s.strip().lower() for s in v.split(",") if s.strip()],
)
SITE_BASE_URL = config("SITE_BASE_URL", default="http://127.0.0.1:8000")
FRONTEND_BASE_URL = config("FRONTEND_BASE_URL", default="http://localhost:3000")
PAYSTACK_CALLBACK_URL = config("PAYSTACK_CALLBACK_URL", default=f"{FRONTEND_BASE_URL}/checkout/success")
ENABLE_LEGACY_CHECKOUT = config("ENABLE_LEGACY_CHECKOUT", default=False, cast=env_bool)

# -----------------------------------------------------------------------------
# Production security
# -----------------------------------------------------------------------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=IS_PRODUCTION, cast=env_bool)
SESSION_COOKIE_SECURE = config("SESSION_COOKIE_SECURE", default=IS_PRODUCTION, cast=env_bool)
CSRF_COOKIE_SECURE = config("CSRF_COOKIE_SECURE", default=IS_PRODUCTION, cast=env_bool)
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
SESSION_COOKIE_SAMESITE = config("SESSION_COOKIE_SAMESITE", default="None" if IS_PRODUCTION else "Lax")
CSRF_COOKIE_SAMESITE = config("CSRF_COOKIE_SAMESITE", default="None" if IS_PRODUCTION else "Lax")
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "SAMEORIGIN"  # admin popups / receipt preview are same-origin iframes
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=31536000 if IS_PRODUCTION else 0, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = config("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=IS_PRODUCTION, cast=env_bool)
SECURE_HSTS_PRELOAD = config("SECURE_HSTS_PRELOAD", default=IS_PRODUCTION, cast=env_bool)

AXES_FAILURE_LIMIT = config("AXES_FAILURE_LIMIT", default=5, cast=int)
AXES_COOLOFF_TIME = config("AXES_COOLOFF_TIME", default=1, cast=int)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True

OTP_TOTP_ISSUER = config("OTP_TOTP_ISSUER", default="Kbee Admin")

# -----------------------------------------------------------------------------
# Email
# -----------------------------------------------------------------------------
# Mailtrap Email Sending API (preferred). With MAILTRAP_API_TOKEN set, all
# Django mail goes through https://send.api.mailtrap.io/api/send.
MAILTRAP_API_TOKEN = config("MAILTRAP_API_TOKEN", default="")
MAILTRAP_API_URL = config("MAILTRAP_API_URL", default="https://send.api.mailtrap.io/api/send")
MAILTRAP_TIMEOUT = config("MAILTRAP_TIMEOUT", default=20, cast=int)

EMAIL_BACKEND = config(
    "EMAIL_BACKEND",
    default=(
        "kbee.mail.mailtrap.MailtrapAPIBackend"
        if MAILTRAP_API_TOKEN
        else "django.core.mail.backends.smtp.EmailBackend"
        if config("EMAIL_HOST", default="")
        else "django.core.mail.backends.console.EmailBackend"
    ),
)
EMAIL_CA_BUNDLE = config("EMAIL_CA_BUNDLE", default=certifi.where())
os.environ.setdefault("SSL_CERT_FILE", EMAIL_CA_BUNDLE)
os.environ.setdefault("REQUESTS_CA_BUNDLE", EMAIL_CA_BUNDLE)
EMAIL_HOST = config("EMAIL_HOST", default="")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=True, cast=env_bool)
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=False, cast=env_bool)
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="Kbee Computers <no-reply@kbeecomputersgh.com>")
SEND_ORDER_RECEIPT_EMAIL = config("SEND_ORDER_RECEIPT_EMAIL", default=False, cast=env_bool)
# Customer emails when an order becomes packaged / shipped / delivered / cancelled.
SEND_ORDER_STATUS_EMAILS = config("SEND_ORDER_STATUS_EMAILS", default=False, cast=env_bool)

# Brand details used by the email templates.
BRAND = {
    "name": config("BRAND_NAME", default="Kbee Computers"),
    "tagline": config("BRAND_TAGLINE", default="Quality laptops & accessories in Ghana"),
    "logo_url": config("BRAND_LOGO_URL", default=f"{FRONTEND_BASE_URL.rstrip('/')}/logo.jpeg"),
    "site_url": FRONTEND_BASE_URL.rstrip("/"),
    "support_email": config("SUPPORT_EMAIL", default="info@kbeecomputers.com"),
    "support_phone": config("SUPPORT_PHONE", default="+233 24 814 7215"),
    "whatsapp_url": config("SUPPORT_WHATSAPP_URL", default="https://wa.me/233248147215"),
    "address": config("BRAND_ADDRESS", default="Accra Kingsway Building, Shop No. 99, Accra, Ghana"),
}

# -----------------------------------------------------------------------------
# Logging: warnings/errors to stdout so they appear in Dokploy / docker logs
# (e.g. rejected hosts, 500 errors). Django's default sends these nowhere.
# -----------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "[{levelname}] {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": config("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}

# -----------------------------------------------------------------------------
# SITE ANALYTICS
# -----------------------------------------------------------------------------
# Shared secret between the storefront's /api/collect proxy and /api/analytics/collect/.
# When set, only requests carrying it are accepted (recommended in production).
ANALYTICS_INGEST_KEY = config("ANALYTICS_INGEST_KEY", default="")
# Referrers from these hosts count as internal navigation, not a traffic source.
ANALYTICS_OWN_HOSTS = [h.strip() for h in config("ANALYTICS_OWN_HOSTS", default="kbeecomputersgh.com,localhost").split(",") if h.strip()]

# -----------------------------------------------------------------------------
# JAZZMIN SETTINGS
# -----------------------------------------------------------------------------
from jazzmin.menu import Group as NavGroup, Link as NavLink, Model as NavModel  # noqa: E402

# Grouped admin sidebar (replaces Jazzmin's one-list-per-app menu)
ADMIN_SIDE_MENU = [
    NavGroup("Analytics", icon="fas fa-chart-pie", items=[
        NavLink("Site analytics", "admin-analytics", icon="fas fa-chart-pie", permissions=["analytics.view_visitsession"]),
        NavModel("analytics.visitsession", "Visit log", icon="fas fa-list"),
    ]),
    NavGroup("Sales", icon="fas fa-chart-line", items=[
        NavModel("store.order", "Orders", icon="fas fa-file-invoice"),
        NavModel("store.payment", "Payments", icon="fas fa-money-check-dollar"),
    ]),
    NavGroup("Catalogue", icon="fas fa-boxes-stacked", items=[
        NavModel("store.product", "Products", icon="fas fa-box-open"),
        NavModel("store.category", "Categories", icon="fas fa-tags"),
        NavModel("store.review", "Reviews", icon="fas fa-star"),
    ]),
    NavGroup("Storefront", icon="fas fa-store", items=[
        NavLink("View store", BRAND["site_url"] + "/", icon="fas fa-store", new_window=True),
        NavModel("store.heroitem", "Homepage banners", icon="fas fa-bullhorn"),
        NavModel("store.countdowndeal", "Countdown deals", icon="fas fa-hourglass-half"),
        NavModel("store.hotitem", "Hot items", icon="fas fa-fire"),
    ]),
    NavGroup("Customers", icon="fas fa-users", items=[
        NavModel("store.customer", "Customers", icon="fas fa-user-check"),
        NavModel("store.address", "Addresses", icon="fas fa-address-book"),
        NavModel("store.accountdetail", "Account details", icon="fas fa-id-card"),
        NavModel("store.wishlistitem", "Wishlists", icon="fas fa-heart"),
        NavModel("store.cart", "Carts", icon="fas fa-cart-shopping"),
        NavModel("store.cartitem", "Cart items", icon="fas fa-basket-shopping"),
    ]),
    NavGroup("Shipping & checkout", icon="fas fa-truck-fast", items=[
        NavModel("store.shippingregion", "Shipping regions", icon="fas fa-map-location-dot"),
        NavModel("store.shippingtown", "Shipping towns", icon="fas fa-location-dot"),
        NavModel("store.checkoutcharge", "Checkout charges", icon="fas fa-percent"),
    ]),
    NavGroup("Staff & security", icon="fas fa-shield-halved", items=[
        NavModel("auth.user", "Users & admins", icon="fas fa-user-shield"),
        NavModel("store.adminsigninevent", "Admin sign-in log", icon="fas fa-key"),
        NavModel("admin.logentry", "Admin activity log", icon="fas fa-clock-rotate-left"),
        NavModel("auth.group", "Groups", icon="fas fa-users"),
        NavModel("otp_totp.totpdevice", "Authenticator devices", icon="fas fa-mobile-screen"),
        NavModel("axes.accessattempt", "Sign-in attempts", icon="fas fa-right-to-bracket"),
        NavModel("axes.accesslog", "Access log", icon="fas fa-list-check"),
        NavModel("axes.accessfailurelog", "Failed sign-ins", icon="fas fa-triangle-exclamation"),
    ]),
]

JAZZMIN_SETTINGS = {
    "site_title": "Kbee Admin",
    "site_header": "Kbee Computers",
    "site_brand": "Kbee Admin",
    "site_logo": "kbee/logo.jpeg",
    "login_logo": "kbee/logo.jpeg",
    "login_logo_dark": "kbee/logo.jpeg",
    "site_logo_classes": "rounded-3",
    "site_icon": "kbee/logo.jpeg",
    "custom_css": "kbee/admin.css",
    "custom_js": "kbee/admin.js",
    "welcome_sign": "Welcome to Kbee Computers Admin",
    "copyright": "Kbee Computers",

    # Include models that are active in store/admin.py.
    "search_model": [
        "auth.User",
        "store.Order",
        "store.Payment",
    ],

    "user_avatar": None,

    "usermenu_links": [
        {"model": "auth.user"},
        {"name": "View store", "url": BRAND["site_url"] + "/", "new_window": True},
    ],

    "side_menu": ADMIN_SIDE_MENU,
    "show_sidebar": True,
    "navigation_expanded": False,  # groups collapse; the current page's group opens
    "hide_apps": [],
    "hide_models": [],

    # Keep ordering aligned with the models registered in admin.py.
    "order_with_respect_to": [
        "store", "auth",
        "store.product",
        "store.category",
        "store.productgalleryimage",
        "store.heroitem",
        "store.countdowndeal",
        "store.hotitem",
        "store.shippingregion",
        "store.shippingtown",
        "store.checkoutcharge",
        "store.customer",
        "store.address",
        "store.accountdetail",
        "store.cart",
        "store.cartitem",
        "store.wishlistitem",
        "store.review",
        "store.order",
        "store.payment",
    ],

    "custom_links": {
        "store": [
            {
                "name": "Open Frontend",
                "url": BRAND["site_url"] + "/",
                "icon": "fas fa-external-link-alt",
                "new_window": True,
            }
        ]
    },

    # Icons (Font Awesome 5 free)
    "icons": {
        "auth": "fas fa-users-cog",
        "auth.user": "fas fa-user",
        "auth.group": "fas fa-users",

        "store": "fas fa-store",
        "store.category": "fas fa-tags",
        "store.product": "fas fa-box-open",
        "store.productgalleryimage": "fas fa-images",
        "store.heroitem": "fas fa-bullhorn",
        "store.countdowndeal": "fas fa-hourglass-half",
        "store.hotitem": "fas fa-fire",
        "store.shippingregion": "fas fa-map-marked-alt",
        "store.shippingtown": "fas fa-map-marker-alt",
        "store.checkoutcharge": "fas fa-percentage",
        "store.customer": "fas fa-user-check",
        "store.address": "fas fa-address-book",
        "store.accountdetail": "fas fa-id-card",
        "store.cart": "fas fa-shopping-cart",
        "store.cartitem": "fas fa-shopping-basket",
        "store.wishlistitem": "fas fa-heart",
        "store.review": "fas fa-star",
        "store.order": "fas fa-file-invoice",
        "store.orderitem": "fas fa-list-ol",
        "store.payment": "fas fa-money-check-alt",
    },

    "default_icon_parents": "fas fa-chevron-circle-right",
    "default_icon_children": "fas fa-circle",

    "related_modal_active": True,
    "use_google_fonts_cdn": True,
    "show_ui_builder": False,

    "changeform_format": "horizontal_tabs",
    "changeform_format_overrides": {
        # "store.order": "vertical_tabs",  # future
        "auth.user": "collapsible",
    },

    "language_chooser": False,
}

JAZZMIN_UI_TWEAKS = {
    "theme": "default",
    "default_theme_mode": "light",
    "primary": "#1a1a1d",          # Kbee black; yellow accents come from kbee/admin.css
    "navbar": "bg-body",
    "navbar_theme": "light",
    "sidebar": "bg-black",
    "sidebar_theme": "dark",
    "navbar_fixed": True,
    "sidebar_nav_child_indent": True,
}
