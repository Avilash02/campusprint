from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from notifications.services import notify

from .models import OrderStatusHistory, PrintOrder


def remind_uncollected(now=None):
    """Remind students (once) about orders that have been ready for too long, and tell the shop."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=settings.UNCOLLECTED_REMINDER_DAYS)
    ready_long_ago = OrderStatusHistory.objects.filter(
        to_status=PrintOrder.Status.READY, created_at__lt=cutoff
    ).values("order_id")
    orders = PrintOrder.objects.filter(
        status=PrintOrder.Status.READY, reminder_sent_at__isnull=True, pk__in=ready_long_ago
    ).select_related("shop", "student")
    count = 0
    for order in orders:
        notify(
            order.student, "Your prints are waiting",
            f"Order {order.order_number} has been ready at {order.shop.name} for over "
            f"{settings.UNCOLLECTED_REMINDER_DAYS} days. Please collect it.",
            order=order, kind="reminder", link=reverse("orders:detail", args=[order.order_number]),
        )
        order.reminder_sent_at = now
        order.save(update_fields=["reminder_sent_at"])
        count += 1
    return count


@shared_task
def remind_uncollected_orders():
    return remind_uncollected()
