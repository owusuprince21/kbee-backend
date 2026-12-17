"""Admin page: /admin/analytics/ (needs the "view visit" permission)."""
from datetime import timedelta

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, F
from django.db.models.functions import ExtractHour, TruncDate
from django.shortcuts import render
from django.utils import timezone

from .models import PageView, VisitSession
from .views import live_snapshot

RANGES = [(1, "Today"), (7, "7 days"), (30, "30 days"), (90, "90 days")]
DEVICE_ICONS = {"mobile": "fa-mobile-screen", "tablet": "fa-tablet-screen-button", "desktop": "fa-desktop"}


def _change(cur, prev):
    if not cur and not prev:
        return None
    if not prev:
        return {"up": True, "label": "new"}
    pct = (cur - prev) / prev * 100
    return {"up": pct >= 0, "label": f"{pct:+.0f}%"}


def _nice_max(v):
    if v <= 0:
        return 1
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000):
        if v <= step * 4:
            return step * 4
    return v


def _bars(points, width=720, height=220, pad_l=40, pad_b=26, pad_t=10):
    """points: [(label_for_axis or '', tooltip, visitors, pageviews)] -> SVG geometry."""
    plot_w, plot_h = width - pad_l - 8, height - pad_b - pad_t
    top = _nice_max(max([p[3] for p in points] + [p[2] for p in points] + [0]))
    slot = plot_w / max(len(points), 1)
    bw = max(2.0, slot * 0.62)
    bars = []
    for i, (label, tip, visitors, views) in enumerate(points):
        hv = views / top * plot_h
        hu = visitors / top * plot_h
        x = pad_l + i * slot + (slot - bw) / 2
        bars.append({
            "x": round(x, 2), "w": round(bw, 2),
            "vy": round(pad_t + plot_h - hv, 2), "vh": round(hv, 2),
            "uy": round(pad_t + plot_h - hu, 2), "uh": round(hu, 2),
            "lx": round(pad_l + i * slot + slot / 2, 2), "label": label,
            "title": f"{tip}: {visitors} visitor{'s' if visitors != 1 else ''}, {views} page view{'s' if views != 1 else ''}",
        })
    grid = [{"y": round(pad_t + plot_h - plot_h * k / 4, 2), "label": f"{top * k / 4:,.0f}"} for k in range(5)]
    return {"width": width, "height": height, "pad_l": pad_l, "label_y": height - 6, "bars": bars, "grid": grid,
            "has_data": any(p[2] or p[3] for p in points)}


def _breakdown(qs, field, total, limit=8, empty_label="Unknown"):
    rows = list(qs.values(field).annotate(n=Count("id")).order_by("-n")[:limit])
    out = []
    for r in rows:
        key = r[field] or ""
        out.append({"key": key, "label": key or empty_label, "count": r["n"], "pct": round(r["n"] / total * 100, 1) if total else 0})
    return out


def _fmt_duration(seconds):
    seconds = int(seconds or 0)
    m, s = divmod(seconds, 60)
    return f"{m}m {s:02d}s" if m else f"{s}s"


def build(days: int) -> dict:
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = today_start if days == 1 else today_start - timedelta(days=days - 1)
    prev_start = start - (now - start)

    sessions = VisitSession.objects.filter(started_at__gte=start)
    prev_sessions = VisitSession.objects.filter(started_at__gte=prev_start, started_at__lt=start)
    views = PageView.objects.filter(created_at__gte=start)

    visits = sessions.count()
    visitors = sessions.values("visitor_id").distinct().count()
    pageviews = views.count()
    new_visitors = sessions.filter(is_new_visitor=True).values("visitor_id").distinct().count()
    prev_visits = prev_sessions.count()
    prev_visitors = prev_sessions.values("visitor_id").distinct().count()
    prev_pageviews = PageView.objects.filter(created_at__gte=prev_start, created_at__lt=start).count()

    bounced = sessions.filter(pageviews__lte=1).count()
    avg_duration = sessions.aggregate(d=Avg(F("last_seen") - F("started_at")))["d"]
    avg_seconds = avg_duration.total_seconds() if avg_duration else 0

    # chart: hourly for today, daily otherwise
    if days == 1:
        by_hour_u = dict(sessions.annotate(h=ExtractHour("started_at")).values("h").annotate(n=Count("visitor_id", distinct=True)).values_list("h", "n"))
        by_hour_v = dict(views.annotate(h=ExtractHour("created_at")).values("h").annotate(n=Count("id")).values_list("h", "n"))
        points = [(f"{h:02d}h" if h % 3 == 0 else "", f"{h:02d}:00", by_hour_u.get(h, 0), by_hour_v.get(h, 0)) for h in range(24)]
    else:
        by_day_u = dict(sessions.annotate(d=TruncDate("started_at")).values("d").annotate(n=Count("visitor_id", distinct=True)).values_list("d", "n"))
        by_day_v = dict(views.annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id")).values_list("d", "n"))
        every = 1 if days <= 7 else (5 if days <= 30 else 15)
        points = []
        for i in range(days):
            d = (start + timedelta(days=i)).date()
            points.append((f"{d:%d %b}" if i % every == 0 or i == days - 1 else "", f"{d:%a %d %b}", by_day_u.get(d, 0), by_day_v.get(d, 0)))

    top_pages = list(
        views.values("path").annotate(n=Count("id"), visits=Count("session", distinct=True)).order_by("-n")[:12]
    )
    page_max = top_pages[0]["n"] if top_pages else 0
    for p in top_pages:
        p["pct"] = round(p["n"] / page_max * 100, 1) if page_max else 0

    # "today" strip is always about today, whatever range is selected
    t_sessions = VisitSession.objects.filter(started_at__gte=today_start)

    devices = _breakdown(sessions, "device", visits)
    for d in devices:
        d["icon"] = DEVICE_ICONS.get(d["key"], "fa-circle-question")
        d["label"] = d["label"].capitalize()

    return {
        "days": days,
        "ranges": RANGES,
        "period_label": dict(RANGES)[days],
        "generated": now,
        "live": live_snapshot(),
        "today": {
            "visitors": t_sessions.values("visitor_id").distinct().count(),
            "visits": t_sessions.count(),
            "pageviews": PageView.objects.filter(created_at__gte=today_start).count(),
            "new": t_sessions.filter(is_new_visitor=True).values("visitor_id").distinct().count(),
        },
        "kpis": [
            {"label": "Visitors", "icon": "fa-user", "value": f"{visitors:,}", "change": _change(visitors, prev_visitors), "hint": f"{new_visitors:,} new"},
            {"label": "Visits", "icon": "fa-door-open", "value": f"{visits:,}", "change": _change(visits, prev_visits), "hint": "sessions"},
            {"label": "Page views", "icon": "fa-eye", "value": f"{pageviews:,}", "change": _change(pageviews, prev_pageviews), "hint": f"{(pageviews / visits if visits else 0):.1f} per visit"},
            {"label": "Avg. visit", "icon": "fa-stopwatch", "value": _fmt_duration(avg_seconds), "change": None, "hint": f"{(bounced / visits * 100 if visits else 0):.0f}% bounce rate"},
        ],
        "chart": _bars(points),
        "top_pages": top_pages,
        "entry_pages": _breakdown(sessions, "landing_path", visits, 8, "/"),
        "referrers": _breakdown(sessions, "referrer_host", visits, 8, "Direct / none"),
        "utm": _breakdown(sessions.exclude(utm_source=""), "utm_source", visits, 6),
        "devices": devices,
        "browsers": _breakdown(sessions, "browser", visits),
        "os": _breakdown(sessions, "os", visits),
        "countries": _breakdown(sessions, "country", visits, 12),
        "signed_in": sessions.filter(signed_in=True).count(),
        "recent": [
            {**r, "duration": _fmt_duration((r["last_seen"] - r["started_at"]).total_seconds())}
            for r in sessions.order_by("-started_at").values(
                "started_at", "last_seen", "ip_address", "landing_path", "pageviews", "device", "browser", "os", "country", "referrer_host", "signed_in"
            )[:30]
        ],
        "visits": visits,
        "returning": max(visitors - new_visitors, 0),
        "new_visitors": new_visitors,
        "visitors": visitors,
    }


def _check(request):
    if not request.user.has_perm("analytics.view_visitsession"):
        raise PermissionDenied


def analytics_view(request):
    _check(request)
    try:
        days = int(request.GET.get("range", 7))
    except (TypeError, ValueError):
        days = 7
    if days not in dict(RANGES):
        days = 7
    ctx = {**admin.site.each_context(request), "title": "Site analytics", "a": build(days)}
    return render(request, "admin/analytics.html", ctx)


def analytics_live(request):
    _check(request)
    from django.http import JsonResponse

    return JsonResponse(live_snapshot())
