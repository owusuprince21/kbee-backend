import ipaddress
import json
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db.models import F
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import ua as ua_parser
from .models import PageView, VisitSession

ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")


def _clean_path(value: str) -> str:
    value = (value or "/").strip()
    parts = urlsplit(value)
    path = parts.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    # keep only a search query (useful); drop other query strings
    if path == "/search" and parts.query:
        q = [p for p in parts.query.split("&") if p.startswith("q=")]
        if q:
            path = f"{path}?{q[0]}"
    return path[:300]


def _referrer_host(ref: str, own_hosts: set[str]) -> str:
    try:
        host = (urlsplit(ref).hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    if not host or host in own_hosts:
        return ""
    return host[:200]


def _client_ip(request) -> str | None:
    """The visitor's IP. The storefront relay passes it in X-Client-IP (from Cloudflare's
    CF-Connecting-IP); otherwise fall back to the connecting address."""
    for raw in (request.headers.get("X-Client-IP", ""), request.META.get("REMOTE_ADDR", "")):
        raw = (raw or "").split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(raw))
        except ValueError:
            continue
    return None


@csrf_exempt
@require_POST
def collect(request):
    """Ingest a page view ("pv") or heartbeat ("ping") from the storefront tracker."""
    key = getattr(settings, "ANALYTICS_INGEST_KEY", "")
    if key and request.headers.get("X-Analytics-Key") != key:
        return HttpResponse(status=403)

    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return HttpResponse(status=400)
    if not isinstance(data, dict):
        return HttpResponse(status=400)

    kind = data.get("t")
    vid, sid = str(data.get("vid") or ""), str(data.get("sid") or "")
    if kind not in ("pv", "ping") or not ID_RE.match(vid) or not ID_RE.match(sid):
        return HttpResponse(status=400)

    agent = request.headers.get("User-Agent", "")[:500]
    if ua_parser.is_bot(agent):
        return HttpResponse(status=204)

    now = timezone.now()
    path = _clean_path(str(data.get("path") or "/"))
    signed_in = bool(data.get("auth"))

    session = VisitSession.objects.filter(session_id=sid).first()
    if session is None:
        if kind == "ping":
            return HttpResponse(status=204)  # heartbeat for a session we never saw: ignore
        try:
            width = int(data.get("w") or 0) or None
        except (TypeError, ValueError):
            width = None
        parsed = ua_parser.parse(agent, width)
        country = (request.headers.get("X-Country") or "").upper()
        own = {h.lower().removeprefix("www.") for h in getattr(settings, "ANALYTICS_OWN_HOSTS", [])}
        seen_before = VisitSession.objects.filter(visitor_id=vid).exists()
        session = VisitSession.objects.create(
            session_id=sid,
            visitor_id=vid,
            is_new_visitor=not seen_before and not data.get("returning"),
            started_at=now,
            last_seen=now,
            landing_path=path,
            current_path=path,
            referrer_host=_referrer_host(str(data.get("ref") or ""), own),
            utm_source=str(data.get("utm") or "")[:100],
            country=country if COUNTRY_RE.match(country) and country not in ("XX", "T1") else "",
            signed_in=signed_in,
            ip_address=_client_ip(request),
            **parsed,
        )

    if kind == "pv":
        PageView.objects.create(session=session, path=path, title=str(data.get("title") or "")[:200], created_at=now)
        VisitSession.objects.filter(pk=session.pk).update(
            last_seen=now, current_path=path, pageviews=F("pageviews") + 1, signed_in=signed_in or F("signed_in")
        )
    else:
        VisitSession.objects.filter(pk=session.pk).update(last_seen=now, current_path=path)
    return HttpResponse(status=204)


ACTIVE_WINDOW = timedelta(minutes=5)


def live_snapshot() -> dict:
    """Who is on the site right now (seen in the last 5 minutes)."""
    since = timezone.now() - ACTIVE_WINDOW
    rows = list(
        VisitSession.objects.filter(last_seen__gte=since)
        .order_by("-last_seen")
        .values("current_path", "device", "browser", "os", "country", "referrer_host", "ip_address", "started_at", "last_seen", "pageviews")[:50]
    )
    pages: dict[str, int] = {}
    for r in rows:
        pages[r["current_path"]] = pages.get(r["current_path"], 0) + 1
    return {
        "active": VisitSession.objects.filter(last_seen__gte=since).count(),
        "pages": sorted(({"path": p, "count": c} for p, c in pages.items()), key=lambda x: -x["count"])[:10],
        "sessions": [
            {
                **{k: r[k] for k in ("current_path", "device", "browser", "os", "country", "referrer_host", "ip_address", "pageviews")},
                "duration": int((r["last_seen"] - r["started_at"]).total_seconds()),
            }
            for r in rows
        ],
    }

