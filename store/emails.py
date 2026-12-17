"""
Branded transactional emails for Kbee Computers.

Every email renders `store/emails/<name>.html` (extends `base.html`) and
`store/emails/<name>.txt`, and is sent through the configured backend
(Mailtrap API in production) with a Mailtrap category for reporting.
"""
from __future__ import annotations

import logging
from decimal import Decimal

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Order, OrderStatus, PaymentStatus

log = logging.getLogger(__name__)


# Status emails: what the customer is told at each step.
STATUS_CONTENT = {
    OrderStatus.PACKAGED: {
        "subject": "Your order {code} is packed",
        "preheader": "Your items are packed and getting ready to leave our store.",
        "headline": "Your order is packed",
        "intro": "Good news! We have checked and packed your items. They will be on their way to you shortly.",
        "category": "order-packaged",
        "step": 2,
    },
    OrderStatus.SHIPPED: {
        "subject": "Your order {code} is on its way",
        "preheader": "Your order has left our store and is heading to you.",
        "headline": "Your order is on its way",
        "intro": "Your order has left our store and is heading to your delivery address. "
                 "Please keep your phone close so our delivery partner can reach you.",
        "category": "order-shipped",
        "step": 3,
    },
    OrderStatus.DELIVERED: {
        "subject": "Your order {code} has been delivered",
        "preheader": "Enjoy your new tech. We're here if you need anything.",
        "headline": "Your order has been delivered",
        "intro": "Your order has been delivered. Thank you for shopping with us. "
                 "We hope you enjoy your new tech!",
        "category": "order-delivered",
        "step": 4,
    },
    OrderStatus.CANCELLED: {
        "subject": "Your order {code} has been cancelled",
        "preheader": "Your order has been cancelled. Contact us if you have any questions.",
        "headline": "Your order has been cancelled",
        "intro": "Your order has been cancelled. If you did not request this, or you have questions "
                 "about a payment for this order, please reply to this email or contact our support team.",
        "category": "order-cancelled",
        "step": 0,
    },
}
STATUS_EMAIL_STATUSES = frozenset(STATUS_CONTENT)

TRACKER_STEPS = ["Confirmed", "Packed", "Shipped", "Delivered"]


# ---------------------------------------------------------------- helpers
def brand() -> dict:
    return dict(getattr(settings, "BRAND", {}) or {})


def money(value, currency: str = "GHS") -> str:
    try:
        amount = Decimal(str(value or "0"))
    except Exception:
        amount = Decimal("0")
    return f"{currency} {amount:,.2f}"


def _absolute_backend_url(path: str) -> str:
    base = getattr(settings, "SITE_BASE_URL", "").rstrip("/")
    return f"{base}{path}" if base else path


def order_page_url(order: Order) -> str:
    return f"{brand().get('site_url', '')}/orders/{order.code}"


def _payment_label(order: Order) -> str:
    payment = (
        order.payments.filter(status=PaymentStatus.SUCCESSFUL).order_by("-paid_at").first()
        or order.payments.order_by("-created_at").first()
    )
    if not payment:
        return ""
    if payment.network:
        return payment.get_network_display()  # e.g. "MTN MoMo"
    channel = (payment.channel or "").strip().lower()
    labels = {"mobile_money": "Mobile Money", "card": "Card", "bank": "Bank", "bank_transfer": "Bank transfer", "ussd": "USSD"}
    return labels.get(channel, channel.replace("_", " ").title())


def order_context(order: Order) -> dict:
    items = []
    for item in order.items.all():
        line_total = (item.unit_price or 0) * (item.quantity or 0)
        items.append({
            "name": item.product_name,
            "quantity": item.quantity,
            "unit_price": money(item.unit_price, order.currency),
            "line_total": money(line_total, order.currency),
            "image_url": item.image_url if (item.image_url or "").startswith("https://") else "",
            "url": f"{brand().get('site_url', '')}/product/{item.product_slug}" if item.product_slug else "",
        })
    address_lines = [
        order.ship_full_name,
        order.ship_line1,
        order.ship_line2,
        ", ".join(p for p in [order.ship_city, order.ship_region] if p),
        order.ship_country,
    ]
    return {
        "order": order,
        "customer_name": (order.ship_full_name or order.customer.full_name or "there").split(" ")[0],
        "items": items,
        "subtotal": money(order.subtotal, order.currency),
        "shipping": money(order.shipping, order.currency),
        "payment_charge": money(order.payment_charge, order.currency) if order.payment_charge else "",
        "total": money(order.total, order.currency),
        "address_lines": [line for line in address_lines if line],
        "ship_phone": order.ship_phone,
        "order_url": order_page_url(order),
        "receipt_download_url": _absolute_backend_url(reverse("order-receipt-download", args=[order.code])),
        "order_date": timezone.localtime(order.created_at).strftime("%d %b %Y") if order.created_at else "",
        "payment_label": _payment_label(order),
    }


def send_branded_email(
    *,
    to: list[str],
    subject: str,
    template: str,
    context: dict,
    category: str = "",
    attachments: list[tuple[str, bytes, str]] | None = None,
    custom_variables: dict | None = None,
) -> bool:
    """Render templates/store/emails/<template>.{html,txt} and send it."""
    b = brand()
    ctx = {"brand": b, "year": timezone.now().year, "subject": subject, **context}
    html_body = render_to_string(f"store/emails/{template}.html", ctx)
    text_body = render_to_string(f"store/emails/{template}.txt", ctx)

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=to,
        reply_to=[b["support_email"]] if b.get("support_email") else None,
    )
    msg.attach_alternative(html_body, "text/html")
    for filename, content, mimetype in attachments or []:
        msg.attach(filename, content, mimetype)
    msg.mailtrap_category = category
    msg.mailtrap_custom_variables = custom_variables or {}

    try:
        return msg.send(fail_silently=False) > 0
    except Exception:
        log.exception("Failed to send %r email to %s", template, to)
        return False


# ---------------------------------------------------------------- emails
def customer_email(order: Order) -> str:
    """Where order emails go. Guests count too: they gave their email at checkout.
    Placeholder addresses for guests who never gave one are skipped."""
    email = (order.customer.email or "").strip()
    if not email or email.lower().endswith("@guest.local"):
        return ""
    return email


def send_order_receipt(order: Order, pdf_bytes: bytes | None = None) -> bool:
    email = customer_email(order)
    if not email:
        return False
    ctx = order_context(order)
    attachments = [(f"kbee-receipt-{order.code}.pdf", pdf_bytes, "application/pdf")] if pdf_bytes else None
    return send_branded_email(
        to=[email],
        subject=f"Order confirmed: {order.code} | {brand().get('name', 'Kbee Computers')}",
        template="order_receipt",
        context={
            **ctx,
            "preheader": f"Thanks for your order! Your payment of {ctx['total']} was received.",
            "tracker_step": 1,
            "tracker_steps": TRACKER_STEPS,
        },
        category="order-receipt",
        attachments=attachments,
        custom_variables={"order_code": order.code},
    )


def send_order_status_email(order: Order, status: str | None = None) -> bool:
    status = status or order.status
    content = STATUS_CONTENT.get(status)
    email = customer_email(order)
    if not content or not email:
        return False
    ctx = order_context(order)
    return send_branded_email(
        to=[email],
        subject=content["subject"].format(code=order.code),
        template="order_status",
        context={
            **ctx,
            **{k: v for k, v in content.items() if k != "subject"},
            "status": status,
            "is_cancelled": status == OrderStatus.CANCELLED,
            "tracker_step": content["step"],
            "tracker_steps": TRACKER_STEPS,
        },
        category=content["category"],
        custom_variables={"order_code": order.code, "status": str(status)},
    )


def send_verification_email(email: str, verify_url: str, name: str = "") -> bool:
    first = (name or "").strip().split(" ")[0]
    return send_branded_email(
        to=[email],
        subject=f"Verify your email | {brand().get('name', 'Kbee Computers')}",
        template="verify_email",
        context={
            "email": email,
            "verify_url": verify_url,
            "customer_name": first or "there",
            "help_heading": "Need help with your account?",
            "footer_reason": "You are receiving this email because this address was used for a Kbee Computers account.",
            "preheader": "Confirm your email address to activate your Kbee Computers account.",
        },
        category="email-verification",
    )


def send_password_reset_email(email: str, reset_url: str, name: str = "", google_only: bool = False) -> bool:
    first = (name or "").strip().split(" ")[0]
    b = brand()
    return send_branded_email(
        to=[email],
        subject=f"Reset your password | {b.get('name', 'Kbee Computers')}",
        template="reset_password",
        context={
            "email": email,
            "reset_url": reset_url,
            "signin_url": f"{getattr(settings, 'FRONTEND_BASE_URL', '').rstrip('/')}/signin",
            "google_only": google_only,
            "customer_name": first or "there",
            "help_heading": "Need help with your account?",
            "footer_reason": "You are receiving this email because this address was used for a Kbee Computers account.",
            "preheader": "Use this link to choose a new password for your Kbee Computers account.",
        },
        category="password-reset",
    )
