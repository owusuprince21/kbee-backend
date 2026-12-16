"""
Public status endpoints.

- "/"            branded status page with live checks (HTML)
- "/api/health/" JSON for uptime monitors; HTTP 503 when the database is down

Only coarse states are shown ("Operational", "Not configured"): no hostnames,
versions of dependencies, keys or other configuration details.
"""
from __future__ import annotations

import os
import time

from django.conf import settings
from django.db import connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

_STARTED_AT = time.time()


def _check_database() -> dict:
    started = time.perf_counter()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return {"ok": True, "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception:
        return {"ok": False, "latency_ms": None}


def _uptime() -> str:
    seconds = int(time.time() - _STARTED_AT)
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes = seconds // 60
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _configured_services() -> list[dict]:
    storage = getattr(settings, "MEDIA_STORAGE", "local")
    email_backend = getattr(settings, "EMAIL_BACKEND", "")
    firebase = any(
        os.environ.get(name)
        for name in (
            "FIREBASE_CREDENTIALS_FILE", "FIREBASE_CREDENTIALS", "FIREBASE_SERVICE_ACCOUNT_JSON",
            "FIREBASE_CLIENT_EMAIL", "GOOGLE_APPLICATION_CREDENTIALS",
        )
    )
    payments = bool(getattr(settings, "PAYSTACK_SECRET_KEY", ""))
    return [
        {"name": "Media storage", "ok": storage == "s3", "detail": "Cloud storage" if storage == "s3" else "Local disk"},
        {"name": "Email delivery", "ok": "console" not in email_backend, "detail": "Configured" if "console" not in email_backend else "Not configured"},
        {"name": "Customer sign-in", "ok": firebase, "detail": "Configured" if firebase else "Not configured"},
        {"name": "Payments", "ok": payments, "detail": "Configured" if payments else "Not configured"},
    ]


@never_cache
def index_page(request: HttpRequest) -> HttpResponse:
    db = _check_database()
    services = _configured_services()
    all_ok = db["ok"] and all(s["ok"] for s in services)
    context = {
        "brand": getattr(settings, "BRAND", {}),
        "db": db,
        "services": services,
        "overall": "operational" if all_ok else ("degraded" if db["ok"] else "down"),
        "uptime": _uptime(),
        "server_time": timezone.now().strftime("%d %b %Y, %H:%M:%S UTC"),
        "version": os.environ.get("APP_VERSION", "")[:12],
        "year": timezone.now().year,
    }
    return render(request, "index.html", context, status=200 if db["ok"] else 503)


@never_cache
def health_check(request: HttpRequest) -> JsonResponse:
    db = _check_database()
    payload = {"status": "ok" if db["ok"] else "error", "database": "ok" if db["ok"] else "unavailable"}
    return JsonResponse(payload, status=200 if db["ok"] else 503)
