from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from store.models import Category, HeroItem, MainCategory, Product

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# 1x1 GIF
PIXEL = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
         b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


@override_settings(STORAGES=STORAGES)
class HeroBannerTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name=MainCategory.choices[0][0])
        self.product = Product.objects.create(
            category=cat, name="Dell XPS 15", description="Thin and powerful.",
            price=Decimal("9000.00"), discount_price=Decimal("8500.00"), main_image="products/xps.jpg",
        )

    def test_promo_requires_image_and_headline(self):
        with self.assertRaises(ValidationError) as ctx:
            HeroItem(headline="").full_clean()
        self.assertIn("image", ctx.exception.message_dict)
        self.assertIn("headline", ctx.exception.message_dict)

    def test_product_slide_needs_nothing_else(self):
        HeroItem(product=self.product).full_clean()  # no error

    def test_cta_url_must_be_path_or_https(self):
        with self.assertRaises(ValidationError) as ctx:
            HeroItem(product=self.product, cta_url="javascript:alert(1)").full_clean()
        self.assertIn("cta_url", ctx.exception.message_dict)
        HeroItem(product=self.product, cta_url="/category/laptops").full_clean()
        HeroItem(product=self.product, cta_url="https://wa.me/233248147215").full_clean()

    def test_api_returns_both_kinds_in_order_and_hides_inactive(self):
        promo = HeroItem.objects.create(
            headline="Back to school sale", subheadline="Up to 30% off laptops",
            image=SimpleUploadedFile("promo.gif", PIXEL, content_type="image/gif"),
            cta_text="See deals", cta_url="/shop", position=1,
        )
        HeroItem.objects.create(product=self.product, position=2)
        HeroItem.objects.create(headline="Hidden", image=SimpleUploadedFile("h.gif", PIXEL), position=0, active=False)

        data = self.client.get("/api/hero/").json()
        self.assertEqual([s["kind"] for s in data], ["promo", "product"])

        p, d = data
        self.assertEqual((p["title"], p["subtitle"], p["cta_label"], p["cta_href"]),
                         ("Back to school sale", "Up to 30% off laptops", "See deals", "/shop"))
        self.assertIn(promo.image.name, p["image_url"])
        self.assertIsNone(p["price"])

        self.assertEqual((d["title"], d["subtitle"], d["cta_label"], d["cta_href"]),
                         ("Dell XPS 15", "Thin and powerful.", "Shop Now", "/product/dell-xps-15"))
        self.assertEqual((d["price"], d["discount_price"]), ("9000.00", "8500.00"))
        self.assertIn("products/xps.jpg", d["image_url"])

    def test_product_slide_overrides(self):
        HeroItem.objects.create(product=self.product, headline="XPS is back", cta_text="Order now",
                                image=SimpleUploadedFile("o.gif", PIXEL))
        s = self.client.get("/api/hero/").json()[0]
        self.assertEqual((s["title"], s["cta_label"]), ("XPS is back", "Order now"))
        self.assertIn("hero/", s["image_url"])
