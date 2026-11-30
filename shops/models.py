import secrets
from datetime import timedelta
from statistics import median

from django.db import models
from django.utils import timezone


def new_qr_token():
    return secrets.token_urlsafe(16)


class ShopQuerySet(models.QuerySet):
    def visible(self):
        """Shops students may see (activated by the administrator)."""
        return self.filter(is_active=True)

    def open_for_orders(self):
        return self.visible().filter(is_accepting_orders=True)


class Shop(models.Model):
    name = models.CharField(max_length=120)
    location = models.CharField(max_length=200, help_text="e.g. Library ground floor, near main gate")
    description = models.TextField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    contact_email = models.EmailField(blank=True)
    opening_time = models.TimeField(null=True, blank=True)
    closing_time = models.TimeField(null=True, blank=True)
    opening_days = models.CharField(max_length=60, blank=True, default="Mon–Sat")
    # Set by administrator: whether the shop exists on the platform at all.
    is_active = models.BooleanField(default=True, db_index=True)
    # Set by shopkeeper: temporary availability (e.g. out of paper, closed today).
    is_accepting_orders = models.BooleanField(default=True)
    availability_note = models.CharField(max_length=160, blank=True)
    qr_token = models.CharField(max_length=40, unique=True, default=new_qr_token, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ShopQuerySet.as_manager()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def regenerate_qr_token(self):
        self.qr_token = new_qr_token()
        self.save(update_fields=["qr_token", "updated_at"])

    @property
    def hours_display(self):
        if self.opening_time and self.closing_time:
            fmt = "%I:%M %p"
            return f"{self.opening_days} · {self.opening_time.strftime(fmt).lstrip('0')}–{self.closing_time.strftime(fmt).lstrip('0')}"
        return self.opening_days or ""

    @property
    def can_take_orders(self):
        return self.is_active and self.is_accepting_orders and hasattr(self, "pricing")

    def pending_order_count(self):
        from orders.models import PrintOrder

        return self.orders.filter(status__in=PrintOrder.QUEUE_STATUSES).count()

    def approx_turnaround_minutes(self, min_samples=5, days=30):
        """Median minutes from 'New' to 'Ready' over recent orders.

        Returns None unless there are at least `min_samples` real data points,
        so we never show an invented estimate.
        """
        from orders.models import OrderStatusHistory, PrintOrder

        since = timezone.now() - timedelta(days=days)
        ready = OrderStatusHistory.objects.filter(
            order__shop=self, to_status=PrintOrder.Status.READY, created_at__gte=since
        ).values_list("order_id", "created_at")
        ready_map = dict(ready)
        if len(ready_map) < min_samples:
            return None
        confirmed = OrderStatusHistory.objects.filter(
            order_id__in=ready_map.keys(), to_status=PrintOrder.Status.SUBMITTED
        ).values_list("order_id", "created_at")
        durations = [
            (ready_map[oid] - ts).total_seconds() / 60 for oid, ts in confirmed if ready_map[oid] > ts
        ]
        if len(durations) < min_samples:
            return None
        return max(1, round(median(durations)))
