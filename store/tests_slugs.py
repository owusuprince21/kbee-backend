from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from store.models import Category, MainCategory, Product, ShippingRegion, ShippingTown


class AutoSlugTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name=MainCategory.choices[0][0])

    def _product(self, name, **kw):
        return Product.objects.create(category=self.category, name=name, price=Decimal("100.00"), main_image="products/x.jpg", **kw)

    def test_category_slug_from_name(self):
        self.assertEqual(self.category.slug, self.category.name.replace("_", "-"))

    def test_product_slug_generated_and_unique(self):
        a = self._product("Dell XPS 15")
        b = self._product("Dell XPS 15")
        c = self._product("Dell  XPS 15!")
        self.assertEqual((a.slug, b.slug, c.slug), ("dell-xps-15", "dell-xps-15-2", "dell-xps-15-3"))

    def test_slug_kept_when_renamed(self):
        p = self._product("HP Spectre")
        p.name = "HP Spectre x360"
        p.save()
        p.refresh_from_db()
        self.assertEqual(p.slug, "hp-spectre")

    def test_slug_respects_max_length(self):
        long_name = "Laptop " * 60
        a, b = self._product(long_name), self._product(long_name)
        self.assertLessEqual(len(a.slug), 220)
        self.assertLessEqual(len(b.slug), 220)
        self.assertTrue(b.slug.endswith("-2"))

    def test_unsluggable_name_falls_back(self):
        self.assertEqual(self._product("!!!").slug, "product")

    def test_town_slug_unique_per_region(self):
        r1 = ShippingRegion.objects.create(name="Test Region North")
        r2 = ShippingRegion.objects.create(name="Test Region South")
        self.assertEqual(r1.slug, "test-region-north")
        t1 = ShippingTown.objects.create(region=r1, name="Central")
        t2 = ShippingTown.objects.create(region=r2, name="Central")
        t3 = ShippingTown.objects.create(region=r1, name="Central")
        self.assertEqual((t1.slug, t2.slug, t3.slug), ("central", "central", "central-2"))


PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC)
class AdminSlugFormTests(TestCase):
    """Admins never type a slug: the add form works without one."""

    def setUp(self):
        user = get_user_model().objects.create_superuser("admin", "a@example.com", "pw-123-XYZ-long")
        device = TOTPDevice.objects.create(user=user, name="t", confirmed=True)
        self.client.force_login(user)
        session = self.client.session
        session["otp_device_id"] = device.persistent_id
        session.save()

    def test_region_add_with_inline_towns_without_slugs(self):
        resp = self.client.post("/admin/store/shippingregion/add/", {
            "name": "Volta Region", "position": "1", "active": "on",
            "towns-TOTAL_FORMS": "2", "towns-INITIAL_FORMS": "0", "towns-MIN_NUM_FORMS": "0", "towns-MAX_NUM_FORMS": "1000",
            "towns-0-name": "Ho", "towns-0-fee": "30.00", "towns-0-active": "on",
            "towns-1-name": "Hohoe Town", "towns-1-fee": "40.00", "towns-1-active": "on",
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context.get("errors"))
        region = ShippingRegion.objects.get(name="Volta Region")
        self.assertEqual(region.slug, "volta-region")
        self.assertEqual(sorted(region.towns.values_list("slug", flat=True)), ["ho", "hohoe-town"])

    def test_slug_is_read_only_on_product_form(self):
        html = self.client.get("/admin/store/product/add/").content.decode()
        self.assertNotIn('name="slug"', html)
