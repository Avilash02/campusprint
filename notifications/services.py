"""Notification delivery. Failures are logged and never break the order flow."""
import logging

from django.conf import settings
from django.db import transaction

from .models import Notification

log = logging.getLogger("campusprint.notifications")


def notify(recipient, title, message="", *, order=None, kind="info", link=""):
    try:
        with transaction.atomic():
            n = Notification.objects.create(
                recipient=recipient, order=order, kind=kind, title=title, message=message, link=link
            )
    except Exception:  # noqa: BLE001 - a failed notification must not abort the business action
        log.exception("Failed to create notification for user %s", getattr(recipient, "pk", None))
        return None

    if settings.EMAIL_NOTIFICATIONS and recipient.email:
        transaction.on_commit(lambda: _queue_email(n.pk))
    return n


def _queue_email(notification_id):
    from .tasks import send_notification_email

    try:
        send_notification_email.delay(notification_id)
    except Exception:  # noqa: BLE001
        log.exception("Could not queue email for notification %s", notification_id)


def notify_many(recipients, title, message="", **kwargs):
    for r in recipients:
        notify(r, title, message, **kwargs)
