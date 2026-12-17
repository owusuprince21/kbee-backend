# store/admin.py
from __future__ import annotations

import json

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from .models import (
    # ✅ Needed now (catalog + homepage banners)
    Category,
    Product,
    ProductGalleryImage,
    HeroItem,
    CountdownDeal,
    HotItem,
    ShippingRegion,
    ShippingTown,
    CheckoutCharge,
    Customer,
    Address,
    AccountDetail,
    Cart,
    CartItem,
    WishlistItem,
    Review,
    Order,
    OrderItem,
    Payment,
)

admin.site.site_header = "Kbee Computers"
admin.site.site_title = "Kbee Admin"
admin.site.index_title = "Dashboard"


# =============================================================================
# ACTIVE ADMIN (Needed now)
# =============================================================================

# --------------------
# Product & Gallery
# --------------------
class ProductGalleryInline(admin.TabularInline):
    model = ProductGalleryImage
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "brand",
        "price",
        "discount_price",
        "is_in_stock",
        "stock_quantity",
        "created_at",
    )
    list_filter = ("category", "brand", "is_featured", "is_new_arrival", "is_best_seller", "is_in_stock")
    search_fields = ("name", "slug", "description")
    readonly_fields = ("slug",)
    inlines = [ProductGalleryInline]
    ordering = ("-created_at",)


# --------------------
# Category / Hero / Countdown
# --------------------
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name", "slug")
    readonly_fields = ("slug",)
    ordering = ("name",)


@admin.register(HeroItem)
class HeroItemAdmin(admin.ModelAdmin):
    list_display = ("preview", "title_display", "kind_badge", "position", "active")
    list_display_links = ("preview", "title_display")
    list_editable = ("position", "active")
    list_filter = ("active",)
    search_fields = ("headline", "subheadline", "product__name")
    ordering = ("position", "id")
    autocomplete_fields = ("product",)
    readonly_fields = ("image_preview",)
    fieldsets = (
        ("Feature a product (optional)", {
            "fields": ("product",),
            "description": "Pick a product to feature it: its name, price, photo and page are used automatically. "
                           "Leave empty to create a promo banner with your own image and text.",
        }),
        ("Banner content", {
            "fields": ("badge", "headline", "subheadline", "image", "image_preview", "cta_text", "cta_url"),
            "description": "Required for promo banners (headline + image). For product slides, anything you fill in "
                           "here overrides the product's details.",
        }),
        ("Display", {"fields": ("position", "active")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product")

    @admin.display(description="")
    def preview(self, obj: HeroItem):
        url = _image_url(obj.image) or (_image_url(obj.product.main_image) if obj.product_id else "")
        if not url:
            return mark_safe('<span style="display:inline-block;width:72px;height:40px;border-radius:6px;background:#f0f0ec"></span>')
        return format_html('<img src="{}" style="width:72px;height:40px;object-fit:cover;border-radius:6px;" alt="">', url)

    @admin.display(description="Banner", ordering="headline")
    def title_display(self, obj: HeroItem):
        return obj.headline or (obj.product.name if obj.product_id else "Promo banner")

    @admin.display(description="Type")
    def kind_badge(self, obj: HeroItem):
        if obj.product_id:
            return mark_safe('<span style="font-weight:600;color:#1d4ed8;">Product</span>')
        return mark_safe('<span style="font-weight:600;color:#a16207;">Promo</span>')

    @admin.display(description="Current image")
    def image_preview(self, obj: HeroItem):
        url = _image_url(obj.image) if obj and obj.pk else ""
        if not url:
            return "No custom image (product photo is used for product slides)."
        return format_html('<img src="{}" style="max-width:420px;max-height:220px;border-radius:10px;" alt="">', url)


def _image_url(field) -> str:
    try:
        return field.url if field else ""
    except Exception:
        return ""


@admin.register(CountdownDeal)
class CountdownDealAdmin(admin.ModelAdmin):
    list_display = ("product", "headline", "starts_at", "ends_at", "active", "is_running_display")
    list_filter = ("active",)
    search_fields = ("product__name", "headline", "subheadline")
    ordering = ("-starts_at",)

    @admin.display(description="Running?", boolean=True)
    def is_running_display(self, obj: CountdownDeal):
        return obj.is_running


# --------------------
# Hot Items / Banners
# --------------------
@admin.register(HotItem)
class HotItemAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "product",
        "slot",
        "position",
        "active",
        "is_running_display",
        "starts_at",
        "ends_at",
    )
    list_editable = ("position", "active")
    list_filter = ("active", "slot")
    search_fields = ("title", "product_title", "specs", "product__name")
    ordering = ("position", "-created_at")
    fieldsets = (
        (None, {"fields": ("product", "title", "product_title", "specs")}),
        ("Pricing", {"fields": ("price_override", "compare_at")}),
        ("CTA", {"fields": ("cta_text", "cta_href")}),
        ("Media", {"fields": ("image",)}),
        ("Display", {"fields": ("slot", "position", "starts_at", "ends_at", "active")}),
    )

    @admin.display(description="Running?", boolean=True)
    def is_running_display(self, obj: HotItem):
        return obj.is_running()


class ShippingTownInline(admin.TabularInline):
    model = ShippingTown
    extra = 1
    fields = ("name", "slug", "fee", "active")
    readonly_fields = ("slug",)


@admin.register(ShippingRegion)
class ShippingRegionAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "position", "active", "town_count")
    list_editable = ("position", "active")
    search_fields = ("name", "slug")
    readonly_fields = ("slug",)
    inlines = [ShippingTownInline]
    ordering = ("position", "name")

    @admin.display(description="Towns")
    def town_count(self, obj: ShippingRegion):
        return obj.towns.count()


@admin.register(ShippingTown)
class ShippingTownAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "fee", "active")
    list_filter = ("region", "active")
    search_fields = ("name", "slug", "region__name")
    readonly_fields = ("slug",)


@admin.register(CheckoutCharge)
class CheckoutChargeAdmin(admin.ModelAdmin):
    list_display = ("name", "percentage", "active", "updated_at")
    list_editable = ("percentage", "active")
    search_fields = ("name",)


# --------------------
# Customers / Guest Customers
# --------------------
class AccountDetailInline(admin.StackedInline):
    model = AccountDetail
    can_delete = True
    extra = 0
    max_num = 1
    fields = ("phone", "bio", "created_at", "updated_at")
    readonly_fields = ("created_at", "updated_at")


class AddressInline(admin.TabularInline):
    model = Address
    extra = 0
    fields = ("full_name", "line1", "line2", "city", "region", "postal_code", "country", "phone", "is_default", "created_at")
    readonly_fields = ("created_at",)
    show_change_link = True


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "avatar",
        "full_name_or_email",
        "customer_type",
        "email",
        "phone_number",
        "firebase_uid_short",
        "orders_count",
        "date_joined",
    )
    list_filter = ("is_guest", "date_joined")
    search_fields = ("full_name", "email", "firebase_uid", "guest_key", "account__phone")
    readonly_fields = ("firebase_uid", "guest_key", "is_guest", "date_joined", "avatar_large")
    fieldsets = (
        ("Customer", {"fields": ("avatar_large", "full_name", "email", "photo_url", "is_guest")}),
        ("Identity", {"fields": ("firebase_uid", "guest_key")}),
        ("Timestamps", {"fields": ("date_joined",)}),
    )
    inlines = [AccountDetailInline, AddressInline]
    ordering = ("-date_joined",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_guest=False)

    @admin.display(description="Name / Email", ordering="full_name")
    def full_name_or_email(self, obj: Customer):
        return obj.full_name or obj.email or ("Guest customer" if obj.is_guest else obj.firebase_uid)

    @admin.display(description="Type", ordering="is_guest")
    def customer_type(self, obj: Customer):
        if obj.is_guest:
            return mark_safe('<span style="font-weight:600;color:#92400e;">Guest</span>')
        return mark_safe('<span style="font-weight:600;color:#065f46;">Registered</span>')

    @admin.display(description="Firebase UID")
    def firebase_uid_short(self, obj: Customer):
        uid = obj.firebase_uid or ""
        return uid if len(uid) <= 22 else f"{uid[:10]}...{uid[-8:]}"

    @admin.display(description="Phone")
    def phone_number(self, obj: Customer):
        account_phone = getattr(getattr(obj, "account", None), "phone", "")
        if account_phone:
            return account_phone
        address = obj.addresses.order_by("-is_default", "-created_at").first()
        return getattr(address, "phone", "") or "—"

    @admin.display(description="Orders")
    def orders_count(self, obj: Customer):
        return obj.orders.count()

    @admin.display(description="Avatar")
    def avatar(self, obj: Customer):
        if obj.photo_url:
            return format_html(
                '<img src="{}" style="height:32px;width:32px;border-radius:50%;object-fit:cover;" />',
                obj.photo_url,
            )
        return "—"

    @admin.display(description="Google avatar")
    def avatar_large(self, obj: Customer):
        if obj.photo_url:
            return format_html(
                '<img src="{}" style="height:72px;width:72px;border-radius:50%;object-fit:cover;" />',
                obj.photo_url,
            )
        return "—"


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ("customer", "customer_type", "full_name", "line1", "city", "region", "phone", "is_default", "created_at")
    list_filter = ("is_default", "region", "city", "country", "customer__is_guest")
    search_fields = ("customer__full_name", "customer__email", "customer__firebase_uid", "full_name", "line1", "city", "region", "phone")
    ordering = ("-is_default", "-created_at")
    list_editable = ("is_default",)

    @admin.display(description="Type")
    def customer_type(self, obj: Address):
        return "Guest" if obj.customer.is_guest else "Registered"


@admin.register(AccountDetail)
class AccountDetailAdmin(admin.ModelAdmin):
    list_display = ("customer", "customer_type", "phone", "created_at", "updated_at")
    list_filter = ("customer__is_guest", "created_at")
    search_fields = ("customer__full_name", "customer__email", "customer__firebase_uid", "phone")
    ordering = ("-created_at",)

    @admin.display(description="Type")
    def customer_type(self, obj: AccountDetail):
        return "Guest" if obj.customer.is_guest else "Registered"


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "customer_type", "items_count", "subtotal_display", "created_at", "updated_at", "checked_out_at")
    list_filter = ("customer__is_guest", "checked_out_at", "created_at")
    search_fields = ("customer__full_name", "customer__email", "customer__firebase_uid")
    ordering = ("-updated_at",)

    @admin.display(description="Type")
    def customer_type(self, obj: Cart):
        return "Guest" if obj.customer.is_guest else "Registered"

    @admin.display(description="Items")
    def items_count(self, obj: Cart):
        return obj.items.count()

    @admin.display(description="Subtotal")
    def subtotal_display(self, obj: Cart):
        return f"GHS {obj.subtotal():,.2f}"


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ("cart", "product", "quantity", "unit_price", "added_at")
    search_fields = ("cart__customer__full_name", "cart__customer__email", "product__name")
    ordering = ("-added_at",)


@admin.register(WishlistItem)
class WishlistItemAdmin(admin.ModelAdmin):
    list_display = ("customer", "customer_type", "product", "added_at")
    list_filter = ("customer__is_guest", "added_at")
    search_fields = ("customer__full_name", "customer__email", "product__name")
    ordering = ("-added_at",)

    @admin.display(description="Type")
    def customer_type(self, obj: WishlistItem):
        return "Guest" if obj.customer.is_guest else "Registered"


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "customer", "customer_type", "rating", "created_at")
    list_filter = ("rating", "customer__is_guest", "created_at")
    search_fields = ("product__name", "customer__full_name", "customer__email", "comment")
    ordering = ("-created_at",)

    @admin.display(description="Type")
    def customer_type(self, obj: Review):
        return "Guest" if obj.customer.is_guest else "Registered"


# --------------------
# Orders / Payments
# --------------------
class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "product_name", "product_slug", "image_url", "quantity", "unit_price", "line_total_display")
    fields = ("product", "product_name", "quantity", "unit_price", "line_total_display")

    @admin.display(description="Line total")
    def line_total_display(self, obj: OrderItem):
        try:
            return f"GHS {obj.line_total():,.2f}"
        except Exception:
            return "—"


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "customer",
        "customer_type",
        "status",
        "ship_city",
        "ship_region",
        "currency",
        "total",
        "receipt_link",
        "created_at",
    )
    list_filter = ("status", "customer__is_guest", "currency", "ship_region", "ship_city", "created_at")
    list_editable = ("status",)
    search_fields = (
        "code",
        "customer__email",
        "customer__full_name",
        "ship_full_name",
        "ship_phone",
        "ship_line1",
        "ship_city",
        "ship_region",
    )
    readonly_fields = (
        "code",
        "customer",
        "currency",
        "subtotal",
        "shipping",
        "payment_charge",
        "total",
        "receipt_preview",
        "receipt_link",
        "receipt_generated_at",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        ("Order", {"fields": ("code", "customer", "status", "currency", "subtotal", "shipping", "payment_charge", "total")}),
        ("Shipping", {"fields": ("ship_full_name", "ship_phone", "ship_line1", "ship_line2", "ship_city", "ship_region", "ship_postal", "ship_country")}),
        ("Receipt", {"fields": ("receipt_preview", "receipt_link", "receipt_generated_at")}),
        ("Notes", {"fields": ("notes",)}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )
    inlines = [OrderItemInline]
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("customer",)

    @admin.display(description="Type")
    def customer_type(self, obj: Order):
        if obj.customer.is_guest:
            return mark_safe('<span style="font-weight:600;color:#92400e;">Guest</span>')
        return mark_safe('<span style="font-weight:600;color:#065f46;">Registered</span>')

    @admin.display(description="Receipt")
    def receipt_link(self, obj: Order):
        if not obj.receipt_image:
            return "—"
        try:
            url = reverse("order-receipt", args=[obj.code])
            download_url = reverse("order-receipt-download", args=[obj.code])
            return format_html(
                '<a class="button" href="{0}" target="_blank" rel="noopener">View PDF</a> '
                '<a class="button" href="{1}">Download</a>',
                url,
                download_url,
            )
        except Exception:
            return "—"

    @admin.display(description="Receipt preview")
    def receipt_preview(self, obj: Order):
        if not obj.receipt_image:
            return "—"
        try:
            url = reverse("order-receipt", args=[obj.code])
            download_url = reverse("order-receipt-download", args=[obj.code])
            return format_html(
                '<div style="display:grid;gap:10px;">'
                '<iframe src="{0}" style="width:100%;max-width:760px;height:520px;border:1px solid #e5e7eb;border-radius:6px;background:#fff;"></iframe>'
                '<div>'
                '<a class="button" href="{0}" target="_blank" rel="noopener">Open full receipt</a> '
                '<a class="button" href="{1}">Download PDF</a>'
                '</div>'
                '</div>',
                url,
                download_url,
            )
        except Exception:
            return "—"


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "tx_ref",
        "order_link",
        "status_badge",
        "amount_fmt",
        "currency",
        "channel",
        "network",
        "provider",
        "created_at",
        "paid_at",
    )
    list_filter = ("provider", "status", "currency", "channel", "network", "created_at", "paid_at")
    search_fields = ("tx_ref", "order__code", "order__id", "order__customer__email", "order__customer__full_name")
    readonly_fields = (
        "order",
        "provider",
        "tx_ref",
        "psk_id",
        "channel",
        "network",
        "status",
        "amount",
        "currency",
        "raw_pretty",
        "paid_at",
        "completed_at",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        (None, {"fields": ("order",)}),
        ("Payment", {"fields": ("provider", "tx_ref", "status", "amount", "currency", "channel", "network", "psk_id")}),
        ("Timestamps", {"fields": ("created_at", "paid_at", "completed_at", "updated_at")}),
        ("Gateway Payload", {"fields": ("raw_pretty",)}),
    )
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("order", "order__customer")

    @admin.display(description="Order")
    def order_link(self, obj: Payment):
        if not obj.order_id:
            return "—"
        url = reverse("admin:store_order_change", args=[obj.order_id])
        code = getattr(obj.order, "code", None) or f"#{obj.order_id}"
        cust = getattr(getattr(obj.order, "customer", None), "full_name", "") or ""
        label = f"{code} — {cust}" if cust else str(code)
        return format_html('<a href="{}">{}</a>', url, label)

    @admin.display(description="Status")
    def status_badge(self, obj: Payment):
        colors = {
            "pending": ("#6b7280", "#f3f4f6"),
            "successful": ("#065f46", "#d1fae5"),
            "failed": ("#991b1b", "#fee2e2"),
            "cancelled": ("#92400e", "#fef3c7"),
        }
        fg, bg = colors.get(obj.status, ("#111827", "#e5e7eb"))
        text = (obj.status or "").title()
        return format_html(
            '<span style="padding:.15rem .5rem;border-radius:.5rem;background:{};color:{};font-weight:600;">{}</span>',
            bg,
            fg,
            text,
        )

    @admin.display(description="Amount")
    def amount_fmt(self, obj: Payment):
        try:
            return f"GHS {obj.amount:,.2f}"
        except Exception:
            return "—"

    @admin.display(description="Raw payload")
    def raw_pretty(self, obj: Payment):
        try:
            pretty = json.dumps(obj.raw or {}, indent=2, ensure_ascii=False)
        except Exception:
            pretty = str(obj.raw)
        return mark_safe(f'<pre style="white-space:pre-wrap;word-wrap:break-word;">{pretty}</pre>')


# =============================================================================
# INACTIVE / FUTURE ADMIN (Commented out intentionally)
# Old login/cart/checkout/payments admin panels
# =============================================================================

# --------------------
# Customer + inlines (AccountDetail & Address)
# --------------------
# class AccountDetailInline(admin.StackedInline):
#     model = AccountDetail
#     can_delete = True
#     extra = 0
#     max_num = 1
#     fieldsets = ((None, {"fields": ("phone", "bio")}),)
#
#
# class AddressInline(admin.TabularInline):
#     model = Address
#     extra = 0
#     fields = ("full_name", "line1", "line2", "city", "region", "postal_code", "country", "phone", "is_default")
#     show_change_link = True
#
#
# @admin.register(Customer)
# class CustomerAdmin(admin.ModelAdmin):
#     list_display = ("full_name_or_email", "email", "firebase_uid", "date_joined", "avatar")
#     search_fields = ("full_name", "email", "firebase_uid")
#     ordering = ("-date_joined",)
#     inlines = [AccountDetailInline, AddressInline]
#
#     @admin.display(description="Name / Email")
#     def full_name_or_email(self, obj: Customer):
#         return obj.full_name or obj.email
#
#     @admin.display(description="Avatar")
#     def avatar(self, obj: Customer):
#         if obj.photo_url:
#             return format_html(
#                 '<img src="{}" style="height:32px;width:32px;border-radius:50%;object-fit:cover;" />',
#                 obj.photo_url,
#             )
#         return "-"
#
#
# --------------------
# Address (standalone)
# --------------------
# @admin.register(Address)
# class AddressAdmin(admin.ModelAdmin):
#     list_display = ("customer", "full_name", "line1", "city", "region", "phone", "is_default", "created_at")
#     list_filter = ("is_default", "region", "city", "country")
#     search_fields = ("customer__full_name", "customer__email", "full_name", "line1", "city", "region", "phone")
#     ordering = ("-is_default", "-created_at")
#     list_editable = ("is_default",)
#     actions = ["make_default"]
#
#     @admin.action(description="Mark selected address(es) as default for their customer")
#     def make_default(self, request, queryset):
#         for addr in queryset:
#             if not addr.is_default:
#                 addr.is_default = True
#                 addr.save()
#
#
# --------------------
# Account Detail (standalone)
# --------------------
# @admin.register(AccountDetail)
# class AccountDetailAdmin(admin.ModelAdmin):
#     list_display = ("customer", "phone", "created_at", "updated_at")
#     search_fields = ("customer__full_name", "customer__email", "phone")
#     ordering = ("-created_at",)
#
#
# --------------------
# Carts / Wishlist / Reviews
# --------------------
# @admin.register(Cart)
# class CartAdmin(admin.ModelAdmin):
#     list_display = ("id", "customer", "created_at", "updated_at", "checked_out_at")
#     search_fields = ("customer__full_name", "customer__email")
#     ordering = ("-updated_at",)
#
#
# @admin.register(CartItem)
# class CartItemAdmin(admin.ModelAdmin):
#     list_display = ("cart", "product", "quantity", "unit_price", "added_at")
#     search_fields = ("cart__customer__full_name", "product__name")
#     ordering = ("-added_at",)
#
#
# @admin.register(WishlistItem)
# class WishlistItemAdmin(admin.ModelAdmin):
#     list_display = ("customer", "product", "added_at")
#     search_fields = ("customer__full_name", "product__name")
#     ordering = ("-added_at",)
#
#
# @admin.register(Review)
# class ReviewAdmin(admin.ModelAdmin):
#     list_display = ("product", "customer", "rating", "created_at")
#     list_filter = ("rating",)
#     search_fields = ("product__name", "customer__full_name", "comment")
#     ordering = ("-created_at",)
#
#
# --------------------
# Orders / OrderItems / Payment
# --------------------
# class OrderItemInline(admin.TabularInline):
#     model = OrderItem
#     extra = 0
#     can_delete = False
#     readonly_fields = ("product_name", "product_slug", "image_url", "quantity", "unit_price")
#
#
# @admin.register(Order)
# class OrderAdmin(admin.ModelAdmin):
#     list_display = ("code", "customer", "status", "currency", "total", "created_at")
#     list_filter = ("status", "currency", "created_at")
#     search_fields = ("code", "customer__email", "customer__full_name")
#     readonly_fields = ("code", "subtotal", "shipping", "total", "created_at", "updated_at")
#     inlines = [OrderItemInline]
#     ordering = ("-created_at",)
#
#
# @admin.register(Payment)
# class PaymentAdmin(admin.ModelAdmin):
#     list_display = (
#         "tx_ref",
#         "order_link",
#         "status_badge",
#         "amount_fmt",
#         "currency",
#         "network",
#         "provider",
#         "created_at",
#         "paid_at",
#     )
#     list_filter = ("provider", "status", "currency", "network", "created_at", "paid_at")
#     search_fields = ("tx_ref", "order__code", "order__id", "order__customer__email", "order__customer__full_name")
#     readonly_fields = (
#         "order",
#         "provider",
#         "tx_ref",
#         "psk_id",
#         "channel",
#         "network",
#         "status",
#         "amount",
#         "currency",
#         "raw_pretty",
#         "paid_at",
#         "completed_at",
#         "created_at",
#         "updated_at",
#     )
#     fieldsets = (
#         (None, {"fields": ("order",)}),
#         (
#             "Payment",
#             {"fields": ("provider", "tx_ref", "status", "amount", "currency", "network", "channel", "psk_id")},
#         ),
#         ("Timestamps", {"fields": ("created_at", "paid_at", "completed_at", "updated_at")}),
#         ("Gateway Payload (raw)", {"fields": ("raw_pretty",)}),
#     )
#     ordering = ("-created_at",)
#     date_hierarchy = "created_at"
#     list_select_related = ("order", "order__customer")
#
#     @admin.display(description="Order")
#     def order_link(self, obj: Payment):
#         if not obj.order_id:
#             return "—"
#         url = reverse("admin:store_order_change", args=[obj.order_id])
#         code = getattr(obj.order, "code", None) or f"#{obj.order_id}"
#         cust = getattr(getattr(obj.order, "customer", None), "full_name", "") or ""
#         label = f"{code} — {cust}" if cust else str(code)
#         return format_html('<a href="{}">{}</a>', url, label)
#
#     @admin.display(description="Status")
#     def status_badge(self, obj: Payment):
#         colors = {
#             "pending": ("#6b7280", "#f3f4f6"),
#             "successful": ("#065f46", "#d1fae5"),
#             "failed": ("#991b1b", "#fee2e2"),
#             "cancelled": ("#92400e", "#fef3c7"),
#         }
#         fg, bg = colors.get(obj.status, ("#111827", "#e5e7eb"))
#         text = (obj.status or "").title()
#         return format_html(
#             '<span style="padding:.15rem .5rem;border-radius:.5rem;background:{};color:{};font-weight:600;">{}</span>',
#             bg,
#             fg,
#             text,
#         )
#
#     @admin.display(description="Amount")
#     def amount_fmt(self, obj: Payment):
#         try:
#             return f"GHS {obj.amount:,.2f}"
#         except Exception:
#             return "—"
#
#     @admin.display(description="Raw payload", ordering="id")
#     def raw_pretty(self, obj: Payment):
#         try:
#             pretty = json.dumps(obj.raw or {}, indent=2, ensure_ascii=False)
#         except Exception:
#             pretty = str(obj.raw)
#         return mark_safe(f'<pre style="white-space:pre-wrap;word-wrap:break-word;">{pretty}</pre>')



# ---------------------------------------------------------------- staff accounts
from django.contrib.admin.utils import unquote  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin  # noqa: E402

from .models import StaffSecurity  # noqa: E402

User = get_user_model()


class StaffSecurityInline(admin.StackedInline):
    model = StaffSecurity
    can_delete = False
    max_num = 1
    fields = ("must_change_password", "password_changed_at")
    readonly_fields = ("password_changed_at",)
    verbose_name = "Admin sign-in"
    verbose_name_plural = "Admin sign-in"


if admin.site.is_registered(User):
    admin.site.unregister(User)


class StaffTwoStepFilter(admin.SimpleListFilter):
    title = "two-step"
    parameter_name = "two_step"

    def lookups(self, request, model_admin):
        return (("on", "Set up"), ("off", "Not set up (admins)"))

    def queryset(self, request, queryset):
        if self.value() == "on":
            return queryset.filter(totpdevice__confirmed=True).distinct()
        if self.value() == "off":
            return queryset.filter(is_staff=True).exclude(totpdevice__confirmed=True)
        return queryset


@admin.register(User)
class StaffUserAdmin(BaseUserAdmin):
    """Django's user admin, plus: a password set by another admin is temporary, so that
    person must choose their own at the next sign-in (then the authenticator step)."""

    inlines = [StaffSecurityInline]
    list_display = ("username", "full_name", "email", "role", "two_step", "own_password", "last_login", "is_active")
    list_filter = ("is_staff", "is_superuser", "is_active", StaffTwoStepFilter, "groups")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("staff_security").prefetch_related("totpdevice_set")

    @admin.display(description="Name")
    def full_name(self, obj):
        return obj.get_full_name() or "—"

    @admin.display(description="Role", ordering="is_superuser")
    def role(self, obj):
        if obj.is_superuser:
            return mark_safe('<span style="font-weight:700;color:#111">Super admin</span>')
        if obj.is_staff:
            return mark_safe('<span style="font-weight:600;color:#3a3d42">Admin</span>')
        return mark_safe('<span style="color:#9a9ca1">Customer</span>')

    @admin.display(description="Two-step (authenticator)")
    def two_step(self, obj):
        if not obj.is_staff:
            return "—"
        if any(d.confirmed for d in obj.totpdevice_set.all()):
            return mark_safe('<span style="color:#067647;font-weight:700">&#10003; Set up</span>')
        return mark_safe('<span style="color:#b54708;font-weight:700">&#9888; Not set up</span>')

    @admin.display(description="Own password")
    def own_password(self, obj):
        if not obj.is_staff:
            return "—"
        rules = getattr(obj, "staff_security", None)
        if rules and rules.must_change_password:
            return mark_safe('<span style="color:#b54708;font-weight:700">&#9888; Temporary</span>')
        if rules and rules.password_changed_at:
            return format_html('<span style="color:#067647;font-weight:700">&#10003; Changed</span> <span style="color:#9a9ca1">{}</span>', rules.password_changed_at.strftime("%d %b %Y"))
        return mark_safe('<span style="color:#067647;font-weight:700">&#10003; Own</span>')

    def user_change_password(self, request, id, form_url=""):
        response = super().user_change_password(request, id, form_url)
        if request.method == "POST" and response.status_code in (301, 302):
            target = self.get_object(request, unquote(id))
            if target and target.pk != request.user.pk and target.is_staff:
                StaffSecurity.objects.update_or_create(user=target, defaults={"must_change_password": True})
        return response



# ---------------------------------------------------------------- security logs
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry  # noqa: E402
from django.urls import NoReverseMatch, reverse  # noqa: E402

from .models import AdminSignInEvent  # noqa: E402


class _ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser  # only super admins may prune the log


@admin.register(AdminSignInEvent)
class AdminSignInEventAdmin(_ReadOnlyAdmin):
    list_display = ("created_at", "who", "outcome", "ip_address", "device")
    list_filter = ("kind", "created_at", "user")
    search_fields = ("username", "ip_address", "user_agent")
    date_hierarchy = "created_at"
    list_per_page = 50

    @admin.display(description="Admin", ordering="username")
    def who(self, obj):
        return obj.user.get_username() if obj.user else (obj.username or "—")

    @admin.display(description="What happened", ordering="kind")
    def outcome(self, obj):
        bad = obj.kind in (AdminSignInEvent.Kind.PASSWORD_FAILED, AdminSignInEvent.Kind.MFA_FAILED)
        colour = "#b42318" if bad else ("#067647" if obj.kind == AdminSignInEvent.Kind.MFA_OK else "#3a3d42")
        return format_html('<span style="color:{};font-weight:600">{}</span>', colour, obj.get_kind_display())

    @admin.display(description="Browser")
    def device(self, obj):
        ua = obj.user_agent or ""
        os_name = next((n for k, n in (("iPhone", "iOS"), ("iPad", "iPadOS"), ("Android", "Android"), ("Windows", "Windows"), ("Mac OS X", "macOS"), ("Linux", "Linux")) if k in ua), "")
        br = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "")
        return " · ".join(x for x in (br, os_name) if x) or "—"


@admin.register(LogEntry)
class AdminActivityAdmin(_ReadOnlyAdmin):
    """Everything admins added, changed or deleted in this dashboard (Django records it)."""

    list_display = ("action_time", "user", "action", "item", "details")
    list_filter = ("action_flag", "user", "content_type", "action_time")
    search_fields = ("object_repr", "change_message", "user__username")
    date_hierarchy = "action_time"
    list_select_related = ("user", "content_type")
    list_per_page = 50

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {"title": "Admin activity log", **(extra_context or {})})

    @admin.display(description="Action", ordering="action_flag")
    def action(self, obj):
        label, colour = {ADDITION: ("Added", "#067647"), CHANGE: ("Changed", "#175cd3"), DELETION: ("Deleted", "#b42318")}.get(obj.action_flag, ("?", "#3a3d42"))
        return format_html('<span style="color:{};font-weight:700">{}</span>', colour, label)

    @admin.display(description="Item")
    def item(self, obj):
        kind = obj.content_type.name.capitalize() if obj.content_type else ""
        if obj.action_flag != DELETION and obj.content_type and obj.object_id:
            try:
                url = reverse(f"admin:{obj.content_type.app_label}_{obj.content_type.model}_change", args=[obj.object_id])
                return format_html('{}: <a href="{}">{}</a>', kind, url, obj.object_repr)
            except NoReverseMatch:
                pass
        return f"{kind}: {obj.object_repr}"

    @admin.display(description="Details")
    def details(self, obj):
        return obj.get_change_message() or "—"
