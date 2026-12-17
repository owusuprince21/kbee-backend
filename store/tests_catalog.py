from decimal import Decimal

from django.test import TestCase, override_settings

from store.models import Category, Customer, MainCategory, Product, Review

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=STORAGES)
class CatalogApiTests(TestCase):
    def setUp(self):
        laptops, accessories = (Category.objects.create(name=n) for n in (MainCategory.choices[0][0], MainCategory.choices[1][0]))
        self.cat = laptops
        mk = lambda name, price, disc=None, **kw: Product.objects.create(
            category=kw.pop("category", laptops), name=name, price=Decimal(price),
            discount_price=Decimal(disc) if disc else None, main_image="products/x.jpg", **kw)
        self.cheap = mk("Cheap Laptop", "1000.00", brand="hp")
        self.sale = mk("Sale Laptop", "5000.00", "3000.00", brand="dell")          # pays 3000
        self.pricey = mk("Pricey Laptop", "9000.00", brand="dell", condition="New")
        self.charger = mk("Charger", "200.00", category=accessories, brand="accessories")
        c1, c2 = (Customer.objects.create(firebase_uid=f"u{i}", email=f"u{i}@x.com") for i in (1, 2))
        Review.objects.create(product=self.sale, customer=c1, rating=Decimal("5.0"), comment="great")
        Review.objects.create(product=self.sale, customer=c2, rating=Decimal("4.0"), comment="good")
        Review.objects.create(product=self.cheap, customer=c1, rating=Decimal("2.0"), comment="meh")

    def names(self, qs=""):
        data = self.client.get(f"/api/products/?{qs}").json()
        return [p["name"] for p in data["results"]]

    def test_rating_fields_in_list_and_detail(self):
        data = {p["name"]: p for p in self.client.get("/api/products/").json()["results"]}
        self.assertEqual((data["Sale Laptop"]["average_rating"], data["Sale Laptop"]["review_count"]), (4.5, 2))
        self.assertEqual((data["Pricey Laptop"]["average_rating"], data["Pricey Laptop"]["review_count"]), (None, 0))
        detail = self.client.get(f"/api/products/{self.sale.slug}/").json()
        self.assertEqual((detail["average_rating"], detail["review_count"]), (4.5, 2))

    def test_price_filter_uses_the_discounted_price(self):
        self.assertEqual(sorted(self.names("price_max=3000")), ["Charger", "Cheap Laptop", "Sale Laptop"])
        self.assertEqual(self.names("price_min=3001&price_max=9500"), ["Pricey Laptop"])

    def test_price_sorting_uses_the_discounted_price(self):
        self.assertEqual(self.names("ordering=effective_price"), ["Charger", "Cheap Laptop", "Sale Laptop", "Pricey Laptop"])
        self.assertEqual(self.names("ordering=-effective_price")[0], "Pricey Laptop")

    def test_top_rated_filter_and_sort(self):
        self.assertEqual(self.names("min_rating=1&ordering=-avg_rating"), ["Sale Laptop", "Cheap Laptop"])

    def test_on_sale_brand_and_search(self):
        self.assertEqual(self.names("on_sale=true"), ["Sale Laptop"])
        self.assertEqual(sorted(self.names("brand=dell")), ["Pricey Laptop", "Sale Laptop"])
        self.assertEqual(self.names("search=charger"), ["Charger"])

    def test_facets_list_only_what_exists(self):
        f = self.client.get("/api/products/facets/").json()
        self.assertEqual({b["value"]: b["count"] for b in f["brands"]}, {"accessories": 1, "dell": 2, "hp": 1})
        self.assertEqual((f["price"]["min"], f["price"]["max"], f["total"]), (200.0, 9000.0, 4))
        self.assertEqual(sum(c["count"] for c in f["categories"]), 4)

        scoped = self.client.get(f"/api/products/facets/?category__slug={self.cat.slug}").json()
        self.assertEqual(scoped["total"], 3)
        self.assertNotIn("accessories", [b["value"] for b in scoped["brands"]])

    def test_related_products_have_ratings(self):
        rel = self.client.get(f"/api/products/{self.cheap.slug}/related/").json()
        self.assertTrue(all("average_rating" in p for p in rel))

    def test_category_has_readable_label(self):
        cats = {c["slug"]: c for c in self.client.get("/api/categories/").json()["results"]}
        self.assertEqual(cats["laptop-chargers"]["label"], "Laptop Chargers")
        product = self.client.get(f"/api/products/{self.charger.slug}/").json()
        self.assertEqual(product["category"]["label"], "Laptop Chargers")

    def test_unrated_products_sort_last_when_ordering_by_rating(self):
        names = self.names("ordering=-avg_rating")
        self.assertEqual(names[:2], ["Sale Laptop", "Cheap Laptop"])
        self.assertEqual(set(names[2:]), {"Pricey Laptop", "Charger"})

    def test_page_size_is_honoured_and_capped(self):
        data = self.client.get("/api/products/?page_size=2").json()
        self.assertEqual((len(data["results"]), data["count"]), (2, 4))
        self.assertIsNotNone(data["next"])
        self.assertEqual(len(self.client.get("/api/products/?page_size=2&page=2").json()["results"]), 2)
        self.assertEqual(len(self.client.get("/api/products/?page_size=9999").json()["results"]), 4)  # capped, not an error
