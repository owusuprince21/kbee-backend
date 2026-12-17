"""Order status emails: sent once, after commit, when Order.status changes."""
import logging

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Order

log = logging.getLogger(__name__)


@receiver(pre_save, sender=Order, dispatch_uid="order_status_remember_previous")
def _remember_previous_status(sender, instance: Order, raw=False, **kwargs):
    if raw or not instance.pk:
        instance._previous_status = None
        return
    instance._previous_status = (
        Order.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
    )


@receiver(post_save, sender=Order, dispatch_uid="order_status_email")
def _email_on_status_change(sender, instance: Order, created=False, raw=False, update_fields=None, **kwargs):
    if raw or created or not getattr(settings, "SEND_ORDER_STATUS_EMAILS", False):
        return
    if update_fields is not None and "status" not in update_fields:
        return
    previous = getattr(instance, "_previous_status", None)
    new_status = instance.status
    if previous is None or previous == new_status:
        return

    from .emails import STATUS_EMAIL_STATUSES, send_order_status_email

    if new_status not in STATUS_EMAIL_STATUSES:
        return
    order_id = instance.pk

    def _send():
        try:
            order = Order.objects.select_related("customer").prefetch_related("items", "payments").get(pk=order_id)
            if order.status == new_status:  # skip if it changed again before commit
                send_order_status_email(order, new_status)
        except Exception:
            log.exception("Failed to send status email for order %s", order_id)

    transaction.on_commit(_send)


# ---------------------------------------------------------------- staff accounts
from django.contrib.auth import get_user_model  # noqa: E402

from .models import StaffSecurity  # noqa: E402


@receiver(post_save, sender=get_user_model(), dispatch_uid="staff_must_change_password")
def _new_staff_must_change_password(sender, instance, created=False, raw=False, **kwargs):
    """Every new admin account signs in with a temporary password and must replace it at the
    first sign-in: accounts made with "Add user" (made staff on the second screen),
    createsuperuser, or an existing user promoted to staff. Admins that already have sign-in
    rules (including everyone who existed before this feature) are left alone."""
    if raw or not instance.is_staff:
        return
    StaffSecurity.objects.get_or_create(user=instance, defaults={"must_change_password": True})
