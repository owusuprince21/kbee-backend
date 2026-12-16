"""
Preview or send the branded emails using an existing order.

    # write HTML previews to a folder (nothing is sent)
    python manage.py send_test_email --preview ./email-previews

    # send one email to yourself through the configured backend (Mailtrap)
    python manage.py send_test_email --to you@example.com --kind receipt
    python manage.py send_test_email --to you@example.com --kind shipped --order KB-1234ABCD
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.template.loader import render_to_string
from django.utils import timezone

from store import emails
from store.models import Order, OrderStatus

KINDS = ["receipt", "packaged", "shipped", "delivered", "cancelled"]


class Command(BaseCommand):
    help = "Preview or send the branded order emails using an existing order."

    def add_arguments(self, parser):
        parser.add_argument("--to", help="Recipient address (overrides the customer's email).")
        parser.add_argument("--kind", choices=KINDS, default="receipt")
        parser.add_argument("--order", help="Order code to use (default: most recent order with items).")
        parser.add_argument("--preview", metavar="DIR", help="Write HTML/TXT previews of every email to DIR instead of sending.")

    def handle(self, *args, to=None, kind="receipt", order=None, preview=None, **opts):
        qs = Order.objects.select_related("customer").prefetch_related("items", "payments")
        obj = qs.filter(code=order).first() if order else qs.filter(items__isnull=False).order_by("-created_at").first()
        if not obj:
            raise CommandError("No order found. Create one first or pass --order CODE.")

        if preview:
            self._preview(obj, Path(preview))
            return

        if not to:
            raise CommandError("Pass --to you@example.com (test emails never go to the real customer).")
        obj.customer.email = to  # in-memory only, never saved

        self.stdout.write(f"Backend: {settings.EMAIL_BACKEND}")
        if kind == "receipt":
            from store.receipts import build_order_receipt_pdf
            ok = emails.send_order_receipt(obj, pdf_bytes=build_order_receipt_pdf(obj))
        else:
            ok = emails.send_order_status_email(obj, getattr(OrderStatus, kind.upper()))
        if not ok:
            raise CommandError("Sending failed; see the log output above.")
        self.stdout.write(self.style.SUCCESS(f"Sent '{kind}' email for {obj.code} to {to}"))

    def _preview(self, order, out: Path):
        out.mkdir(parents=True, exist_ok=True)
        base = {"brand": emails.brand(), "year": timezone.now().year}
        ctx = emails.order_context(order)
        pages = {"receipt": ("order_receipt", {**ctx, "tracker_step": 1, "tracker_steps": emails.TRACKER_STEPS})}
        for kind in KINDS[1:]:
            status = getattr(OrderStatus, kind.upper())
            content = emails.STATUS_CONTENT[status]
            pages[kind] = ("order_status", {
                **ctx, **{k: v for k, v in content.items() if k != "subject"}, "status": status, "is_cancelled": kind == "cancelled",
                "tracker_step": content["step"], "tracker_steps": emails.TRACKER_STEPS,
            })
        for kind, (template, c) in pages.items():
            subject = emails.STATUS_CONTENT.get(getattr(OrderStatus, kind.upper(), ""), {}).get("subject", "Order confirmed: {code}")
            c = {**base, **c, "subject": subject.format(code=order.code)}
            (out / f"{kind}.html").write_text(render_to_string(f"store/emails/{template}.html", c))
            (out / f"{kind}.txt").write_text(render_to_string(f"store/emails/{template}.txt", c))
            self.stdout.write(f"  wrote {out / kind}.html")
        self.stdout.write(self.style.SUCCESS(f"Previews for order {order.code} written to {out}"))
