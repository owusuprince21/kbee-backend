"""
Copy existing media from Cloudinary into the configured storage (S3).

Before the switch, image fields stored Cloudinary identifiers such as
"image/upload/v1781371994/abc123.png", and OrderItem.image_url stored full
https://res.cloudinary.com/... URLs. This command downloads each file from
Cloudinary's public delivery URL, saves it to the current default storage and
rewrites the database value. Rows already migrated are skipped, so it is safe
to run more than once.

Receipts are not copied: they are regenerated from order data into the
private storage (use --skip-receipts to leave them alone).

Usage:
    CLOUDINARY_CLOUD_NAME=<cloud> python manage.py migrate_cloudinary_media --dry-run
    CLOUDINARY_CLOUD_NAME=<cloud> python manage.py migrate_cloudinary_media
(CLOUDINARY_URL=cloudinary://key:secret@<cloud> also works for the cloud name.)
"""
import os
import posixpath
import re
from urllib.parse import urlparse

import requests
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from store.models import Category, CountdownDeal, HotItem, Order, OrderItem, Product, ProductGalleryImage

CLOUDINARY_ID = re.compile(r"^(image|video|raw)/(upload|private|authenticated)/")
CLOUDINARY_HOST = "res.cloudinary.com"

IMAGE_FIELDS = [
    (Category, "image"),
    (Product, "main_image"),
    (ProductGalleryImage, "gallery_image"),
    (CountdownDeal, "image"),
    (HotItem, "image"),
]


def cloud_name_from_env() -> str:
    name = os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()
    if name:
        return name
    url = os.environ.get("CLOUDINARY_URL", "").strip()
    if url:
        return urlparse(url).hostname or ""
    return ""


class Command(BaseCommand):
    help = "Copy Cloudinary-hosted media into the configured media storage and update the database."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only report what would be copied.")
        parser.add_argument("--skip-receipts", action="store_true", help="Do not regenerate order receipts.")
        parser.add_argument("--timeout", type=int, default=30)

    def handle(self, *args, dry_run=False, skip_receipts=False, timeout=30, **opts):
        self.dry_run = dry_run
        self.timeout = timeout
        self.cloud = cloud_name_from_env()
        self.session = requests.Session()
        self.copied: dict[str, str] = {}  # cloudinary id -> stored name
        self.failures = 0

        if not self.cloud and not dry_run:
            raise CommandError("Set CLOUDINARY_CLOUD_NAME (or CLOUDINARY_URL) to download existing files.")

        self.stdout.write(f"Target storage: {default_storage.__class__.__name__}")

        for model, field_name in IMAGE_FIELDS:
            self.migrate_field(model, field_name)
        self.migrate_order_item_snapshots()
        if not skip_receipts:
            self.regenerate_receipts()

        msg = f"Done. {len(self.copied)} file(s) copied, {self.failures} failure(s)."
        if dry_run:
            msg = "[dry run] " + msg
        self.stdout.write(self.style.SUCCESS(msg) if not self.failures else self.style.WARNING(msg))

    # ------------------------------------------------------------------ helpers
    def copy(self, cloudinary_id: str, upload_to: str) -> str | None:
        """Download one Cloudinary asset and save it; returns the stored name."""
        if cloudinary_id in self.copied:
            return self.copied[cloudinary_id]

        filename = posixpath.basename(cloudinary_id.split("?")[0]) or "file"
        target = posixpath.join(upload_to.strip("/"), filename)
        if self.dry_run:
            self.stdout.write(f"  would copy {cloudinary_id} -> {target}")
            self.copied[cloudinary_id] = target
            return target

        url = f"https://{CLOUDINARY_HOST}/{self.cloud}/{cloudinary_id}"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            self.failures += 1
            self.stderr.write(f"  FAILED {url}: {exc}")
            return None

        stored = default_storage.save(target, ContentFile(resp.content))
        self.copied[cloudinary_id] = stored
        self.stdout.write(f"  copied {cloudinary_id} -> {stored}")
        return stored

    def migrate_field(self, model, field_name: str):
        field = model._meta.get_field(field_name)
        upload_to = field.upload_to if isinstance(field.upload_to, str) else ""
        rows = model.objects.exclude(**{f"{field_name}__isnull": True}).exclude(**{field_name: ""})
        self.stdout.write(f"{model.__name__}.{field_name}:")
        for pk, value in rows.values_list("pk", field_name):
            value = str(value)
            if not CLOUDINARY_ID.match(value):
                continue  # already migrated / not a Cloudinary id
            stored = self.copy(value, upload_to)
            if stored and not self.dry_run:
                # .update() avoids touching auto_now fields and model save() side effects
                model.objects.filter(pk=pk).update(**{field_name: stored})

    def migrate_order_item_snapshots(self):
        self.stdout.write("OrderItem.image_url:")
        for pk, url in OrderItem.objects.filter(image_url__contains=CLOUDINARY_HOST).values_list("pk", "image_url"):
            parsed = urlparse(url)
            # /<cloud>/image/upload/v123/abc.png -> image/upload/v123/abc.png
            parts = parsed.path.lstrip("/").split("/", 1)
            if len(parts) != 2 or not CLOUDINARY_ID.match(parts[1]):
                continue
            stored = self.copy(parts[1], "products/")
            if stored and not self.dry_run:
                OrderItem.objects.filter(pk=pk).update(image_url=default_storage.url(stored))

    def regenerate_receipts(self):
        from store.receipts import generate_order_receipt

        orders = Order.objects.exclude(receipt_image__isnull=True).exclude(receipt_image="")
        self.stdout.write(f"Receipts: {orders.count()} to regenerate into private storage")
        if self.dry_run:
            return
        for order in orders.iterator():
            if not generate_order_receipt(order, force=True):
                self.failures += 1
                self.stderr.write(f"  FAILED receipt for order {order.code}")
