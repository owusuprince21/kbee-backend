"""
Admin dashboard metrics: {% kbee_dashboard as d %} in templates/admin/index.html.

Revenue counts orders that were paid (paid, packaged, shipped, delivered),
dated by order creation. The period comes from ?range=7|30|90 (default 30).
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django import template
from django.conf import settings
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDate
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from store.models import Customer, Order, OrderItem, OrderStatus, Product

register = template.Library()

RANGES = (7, 30, 90)
PAID_STATUSES = [OrderStatus.PAID, OrderStatus.PACKAGED, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
LOW_STOCK_THRESHOLD = getattr(settings, "LOW_STOCK_THRESHOLD", 3)

STATUS_STYLE = {
    OrderStatus.PENDING: ("Pending", "#9a9ca1"),
    OrderStatus.PAID: ("Paid", "#2563eb"),
    OrderStatus.PACKAGED: ("Packed", "#7c3aed"),
    OrderStatus.SHIPPED: ("Shipped", "#d97706"),
    OrderStatus.DELIVERED: ("Delivered", "#16a34a"),
    OrderStatus.CANCELLED: ("Cancelled", "#6b7280"),
    OrderStatus.FAILED: ("Failed", "#dc2626"),
}


def _money(value, currency="GHS") -> str:
    value = Decimal(value or 0)
    if value >= 1_000_000:
        return f"{currency} {value / 1_000_000:,.2f}M"
    return f"{currency} {value:,.2f}"


def _change(current, previous) -> dict | None:
    current, previous = Decimal(current or 0), Decimal(previous or 0)
    if previous == 0:
        return None if current == 0 else {"pct": None, "up": True, "label": "New"}
    pct = (current - previous) / previous * 100
    return {"pct": round(pct, 1), "up": pct >= 0, "label": f"{'+' if pct >= 0 else ''}{pct:.1f}%"}


def _url(name: str, *args, query: str = "") -> str:
    try:
        return reverse(name, args=args) + (f"?{query}" if query else "")
    except NoReverseMatch:
        return "#"


def _nice_max(value: float) -> float:
    if value <= 0:
        return 100.0
    magnitude = 10 ** (len(str(int(value))) - 1)
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * magnitude:
            return step * magnitude
    return 10 * magnitude


def _chart(daily: dict, start_date, days: int, currency: str) -> dict:
    width, height, pad_l, pad_b, pad_t = 720, 220, 48, 26, 10
    plot_w, plot_h = width - pad_l - 8, height - pad_b - pad_t
    values = [float(daily.get(start_date + timedelta(days=i), 0)) for i in range(days)]
    top = _nice_max(max(values) if values else 0)
    slot = plot_w / max(days, 1)
    bar_w = max(2.0, slot * 0.66)
    bars = []
    label_every = 1 if days <= 7 else (5 if days <= 30 else 15)
    for i, v in enumerate(values):
        h = (v / top) * plot_h if top else 0
        day = start_date + timedelta(days=i)
        bars.append({
            "x": round(pad_l + i * slot + (slot - bar_w) / 2, 2),
            "y": round(pad_t + plot_h - h, 2),
            "w": round(bar_w, 2),
            "h": round(max(h, 0), 2),
            "title": f"{day:%a %d %b}: {_money(v, currency)}",
            "label": f"{day:%d %b}" if (i % label_every == 0 or i == days - 1) else "",
            "lx": round(pad_l + i * slot + slot / 2, 2),
            "empty": v == 0,
        })
    grid = []
    for k in range(5):
        val = top * k / 4
        grid.append({"y": round(pad_t + plot_h - plot_h * k / 4, 2),
                     "label": f"{val / 1000:,.0f}k" if top >= 10_000 else f"{val:,.0f}"})
    return {"width": width, "height": height, "pad_l": pad_l, "base_y": pad_t + plot_h,
            "label_y": height - 6, "bars": bars, "grid": grid, "has_data": any(values)}


@register.simple_tag(takes_context=True)
def kbee_dashboard(context):
    request = context.get("request")
    try:
        days = int(request.GET.get("range", 30)) if request else 30
    except (TypeError, ValueError):
        days = 30
    if days not in RANGES:
        days = 30

    now = timezone.now()
    start = now - timedelta(days=days)
    prev_start = start - timedelta(days=days)
    currency = Order.objects.values_list("currency", flat=True).first() or "GHS"

    paid = Order.objects.filter(status__in=PAID_STATUSES)
    cur, prev = paid.filter(created_at__gte=start), paid.filter(created_at__gte=prev_start, created_at__lt=start)
    cur_rev = cur.aggregate(s=Sum("total"))["s"] or Decimal(0)
    prev_rev = prev.aggregate(s=Sum("total"))["s"] or Decimal(0)
    cur_cnt, prev_cnt = cur.count(), prev.count()
    cur_aov = cur_rev / cur_cnt if cur_cnt else Decimal(0)
    prev_aov = prev_rev / prev_cnt if prev_cnt else Decimal(0)
    registered = Customer.objects.filter(is_guest=False)
    cur_cust = registered.filter(date_joined__gte=start).count()
    prev_cust = registered.filter(date_joined__gte=prev_start, date_joined__lt=start).count()

    kpis = [
        {"label": "Revenue", "value": _money(cur_rev, currency), "change": _change(cur_rev, prev_rev), "icon": "fa-coins",
         "url": _url("admin:store_order_changelist", query="status__in=paid,packaged,shipped,delivered")},
        {"label": "Paid orders", "value": f"{cur_cnt:,}", "change": _change(cur_cnt, prev_cnt), "icon": "fa-receipt",
         "url": _url("admin:store_order_changelist")},
        {"label": "Average order", "value": _money(cur_aov, currency), "change": _change(cur_aov, prev_aov), "icon": "fa-scale-balanced",
         "url": _url("admin:store_order_changelist")},
        {"label": "New customers", "value": f"{cur_cust:,}", "change": _change(cur_cust, prev_cust), "icon": "fa-user-plus",
         "url": _url("admin:store_customer_changelist")},
    ]

    # Revenue per day
    first_day = (now - timedelta(days=days - 1)).date()
    daily = {
        row["d"]: row["s"] or 0
        for row in paid.filter(created_at__date__gte=first_day)
        .annotate(d=TruncDate("created_at")).values("d").annotate(s=Sum("total"))
    }
    chart = _chart(daily, first_day, days, currency)

    # Status mix for the period (all orders)
    status_counts = dict(
        Order.objects.filter(created_at__gte=start).values_list("status").annotate(n=Count("id")).values_list("status", "n")
    )
    total_orders = sum(status_counts.values())
    statuses = []
    for code, (label, colour) in STATUS_STYLE.items():
        n = status_counts.get(code, 0)
        statuses.append({"label": label, "colour": colour, "count": n,
                         "pct": round(n * 100 / total_orders, 1) if total_orders else 0,
                         "url": _url("admin:store_order_changelist", query=f"status__exact={code}")})

    # Things that need attention (all time)
    to_pack = Order.objects.filter(status=OrderStatus.PAID).count()
    to_ship = Order.objects.filter(status=OrderStatus.PACKAGED).count()
    unpaid = Order.objects.filter(status=OrderStatus.PENDING, created_at__gte=now - timedelta(days=2)).count()
    out_of_stock = Product.objects.filter(Q(stock_quantity=0) | Q(is_in_stock=False)).count()
    low_stock_qs = Product.objects.filter(stock_quantity__gt=0, stock_quantity__lte=LOW_STOCK_THRESHOLD, is_in_stock=True)
    tasks = [
        {"label": "Orders to pack", "count": to_pack, "hint": "Paid, not yet packed", "tone": "blue",
         "url": _url("admin:store_order_changelist", query="status__exact=paid")},
        {"label": "Orders to ship", "count": to_ship, "hint": "Packed, waiting for dispatch", "tone": "violet",
         "url": _url("admin:store_order_changelist", query="status__exact=packaged")},
        {"label": "Awaiting payment", "count": unpaid, "hint": "Started in the last 48 hours", "tone": "grey",
         "url": _url("admin:store_order_changelist", query="status__exact=pending")},
        {"label": "Out of stock", "count": out_of_stock, "hint": "Hidden or unavailable to buy", "tone": "red",
         "url": _url("admin:store_product_changelist")},
    ]

    recent = []
    for o in Order.objects.select_related("customer").order_by("-created_at")[:8]:
        label, colour = STATUS_STYLE.get(o.status, (o.status, "#9a9ca1"))
        recent.append({
            "code": o.code,
            "customer": o.ship_full_name or o.customer.full_name or o.customer.email or "Guest",
            "total": _money(o.total, o.currency),
            "status": label, "colour": colour,
            "when": o.created_at,
            "url": _url("admin:store_order_change", o.pk),
        })

    line_total = ExpressionWrapper(F("unit_price") * F("quantity"), output_field=DecimalField(max_digits=14, decimal_places=2))
    top_products = [
        {"name": r["product_name"], "units": r["units"], "revenue": _money(r["revenue"], currency),
         "url": _url("admin:store_product_change", r["product_id"])}
        for r in OrderItem.objects.filter(order__in=cur)
        .values("product_id", "product_name")
        .annotate(units=Sum("quantity"), revenue=Sum(line_total))
        .order_by("-units", "-revenue")[:5]
    ]
    max_units = max((p["units"] for p in top_products), default=0)
    for p in top_products:
        p["pct"] = round(p["units"] * 100 / max_units) if max_units else 0

    low_stock = [
        {"name": p.name, "qty": p.stock_quantity, "url": _url("admin:store_product_change", p.pk)}
        for p in low_stock_qs.order_by("stock_quantity", "name")[:6]
    ]

    return {
        "days": days,
        "ranges": RANGES,
        "period_label": f"Last {days} days",
        "kpis": kpis,
        "chart": chart,
        "period_revenue": _money(cur_rev, currency),
        "statuses": statuses,
        "total_orders": total_orders,
        "tasks": tasks,
        "recent": recent,
        "top_products": top_products,
        "low_stock": low_stock,
        "low_stock_threshold": LOW_STOCK_THRESHOLD,
        "catalog": {
            "products": Product.objects.count(),
            "live": Product.objects.filter(is_in_stock=True, stock_quantity__gt=0).count(),
        },
        "links": {
            "add_product": _url("admin:store_product_add"),
            "orders": _url("admin:store_order_changelist"),
            "products": _url("admin:store_product_changelist"),
            "hero": _url("admin:store_heroitem_changelist"),
            "deals": _url("admin:store_countdowndeal_changelist"),
            "reviews": _url("admin:store_review_changelist"),
            "payments": _url("admin:store_payment_changelist"),
        },
        "generated": now,
    }
