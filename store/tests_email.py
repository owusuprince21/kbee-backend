import base64
from decimal import Decimal
from unittest import mock

from django.core.mail import EmailMultiAlternatives
from django.test import TestCase, override_settings

from kbee.mail.mailtrap import MailtrapAPIBackend, MailtrapAPIError
from store.emails import send_order_status_email
from store.models import Category, Customer, Order, OrderItem, OrderStatus, Product


def _ok_response(ids=("m-1",)):
    resp = mock.Mock(status_code=200)
    resp.json.return_value = {"success": True, "message_ids": list(ids)}
    return resp


class MailtrapBackendTests(TestCase):
    def test_payload_contains_html_text_attachment_and_category(self):
        backend = MailtrapAPIBackend(api_token="tok", api_url="https://example.test/api/send")
        msg = EmailMultiAlternatives(
            "Hello", "plain body", "Kbee Computers <no-reply@kbeecomputersgh.com>",
            ["Ama <ama@example.com>"], reply_to=["info@kbeecomputers.com"],
        )
        msg.attach_alternative("<p>html body</p>", "text/html")
        msg.attach("r.pdf", b"%PDF-1.4", "application/pdf")
        msg.mailtrap_category = "order-receipt"

        with mock.patch("requests.Session.post", return_value=_ok_response()) as post:
            self.assertEqual(backend.send_messages([msg]), 1)

        payload = post.call_args.kwargs["json"]
        self.assertEqual(post.call_args.args[0], "https://example.test/api/send")
        self.assertEqual(payload["from"], {"email": "no-reply@kbeecomputersgh.com", "name": "Kbee Computers"})
        self.assertEqual(payload["to"], [{"email": "ama@example.com", "name": "Ama"}])
        self.assertEqual(payload["reply_to"], {"email": "info@kbeecomputers.com"})
        self.assertEqual(payload["text"], "plain body")
        self.assertEqual(payload["html"], "<p>html body</p>")
        self.assertEqual(payload["category"], "order-receipt")
        att = payload["attachments"][0]
        self.assertEqual((att["filename"], att["type"]), ("r.pdf", "application/pdf"))
        self.assertEqual(base64.b64decode(att["content"]), b"%PDF-1.4")
        self.assertEqual(msg.mailtrap_message_ids, ["m-1"])

    def test_api_error_raises_unless_fail_silently(self):
        resp = mock.Mock(status_code=401)
        resp.json.return_value = {"success": False, "errors": ["Unauthorized"]}
        msg = EmailMultiAlternatives("s", "b", "a@kbeecomputersgh.com", ["b@example.com"])
        with mock.patch("requests.Session.post", return_value=resp):
            with self.assertRaises(MailtrapAPIError):
                MailtrapAPIBackend(api_token="tok").send_messages([msg])
            self.assertEqual(MailtrapAPIBackend(api_token="tok", fail_silently=True).send_messages([msg]), 0)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    SEND_ORDER_STATUS_EMAILS=True,
)
class OrderStatusEmailTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name=Category._meta.get_field("name").choices[0][0], slug="laptops")
        product = Product.objects.create(category=category, name="Dell XPS 13", slug="dell-xps-13",
                                         price=Decimal("5000.00"), main_image="products/x.jpg")
        customer = Customer.objects.create(email="ama@example.com", full_name="Ama Mensah", is_guest=True)
        self.order = Order.objects.create(customer=customer, ship_line1="12 Oxford St", ship_full_name="Ama Mensah",
                                          status=OrderStatus.PAID, total=Decimal("5000.00"))
        OrderItem.objects.create(order=self.order, product=product, product_name=product.name,
                                 quantity=1, unit_price=Decimal("5000.00"))

    def test_status_change_sends_branded_email_once(self):
        from django.core import mail

        with self.captureOnCommitCallbacks(execute=True):
            self.order.status = OrderStatus.SHIPPED
            self.order.save()
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("on its way", sent.subject)
        self.assertEqual(sent.to, ["ama@example.com"])
        html = sent.alternatives[0][0]
        self.assertIn("Dell XPS 13", html)
        self.assertIn(f"/orders/{self.order.code}", html)
        self.assertNotIn("{code}", html)

        with self.captureOnCommitCallbacks(execute=True):
            self.order.save()  # no status change
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(SEND_ORDER_STATUS_EMAILS=False)
    def test_disabled_by_setting(self):
        from django.core import mail

        with self.captureOnCommitCallbacks(execute=True):
            self.order.status = OrderStatus.DELIVERED
            self.order.save()
        self.assertEqual(len(mail.outbox), 0)

    def test_every_status_template_renders(self):
        from django.core import mail

        for status in (OrderStatus.PACKAGED, OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
            self.assertTrue(send_order_status_email(self.order, status))
        self.assertEqual(len(mail.outbox), 4)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    SEND_ORDER_STATUS_EMAILS=True,
)
class GuestOrderStatusTests(TestCase):
    """Guest orders can be moved through statuses in the admin, and the guest gets the email."""

    def setUp(self):
        self.customer = Customer.objects.create(email="kofi@example.com", full_name="Kofi Guest", is_guest=True,
                                                firebase_uid="guest:abc", guest_key="abc")
        self.order = Order.objects.create(customer=self.customer, ship_full_name="Kofi Guest",
                                          status=OrderStatus.PAID, total=Decimal("100.00"))

    def _admin_save(self, status):
        from django.contrib.admin.sites import site
        from django.contrib.auth import get_user_model
        from django.test import RequestFactory

        model_admin = site._registry[Order]
        request = RequestFactory().post("/")
        request.user = get_user_model().objects.create_superuser("boss", "boss@example.com", "pw-123456789")
        self.assertNotIn("status", model_admin.get_readonly_fields(request, self.order))
        self.order.status = status
        model_admin.save_model(request, self.order, form=None, change=True)

    def test_admin_can_update_guest_order_and_guest_is_emailed(self):
        from django.core import mail

        with self.captureOnCommitCallbacks(execute=True):
            self._admin_save(OrderStatus.SHIPPED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.SHIPPED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["kofi@example.com"])

    def test_placeholder_guest_address_is_not_emailed(self):
        from django.core import mail

        self.customer.email = "abc@guest.local"
        self.customer.save()
        with self.captureOnCommitCallbacks(execute=True):
            self._admin_save(OrderStatus.SHIPPED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.SHIPPED)
        self.assertEqual(len(mail.outbox), 0)
