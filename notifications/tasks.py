import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

from .models import Notification

log = logging.getLogger("campusprint.notifications")


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_notification_email(self, notification_id):
    n = Notification.objects.select_related("recipient").filter(pk=notification_id).first()
    if not n:
        return
    body = n.message
    if n.link:
        body += f"\n\n{settings.SITE_URL}{n.link}"
    try:
        send_mail(f"CampusPrint: {n.title}", body, None, [n.recipient.email])
    except Exception as exc:  # noqa: BLE001
        log.warning("Email for notification %s failed: %s", notification_id, exc)
        raise self.retry(exc=exc)
