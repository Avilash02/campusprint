from django.conf import settings
from django.db import models


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"
        VOID = "void", "Not required"  # order rejected/cancelled before any payment

    order = models.OneToOneField("orders.PrintOrder", on_delete=models.CASCADE, related_name="payment")
    method = models.CharField(max_length=10, choices=[("cash", "Cash at collection"), ("online", "Online payment")])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.order} · {self.get_status_display()}"


class PaymentTransaction(models.Model):
    """Immutable ledger of every payment event (cash receipt, gateway attempt, refund)."""

    class Kind(models.TextChoices):
        CASH_RECEIVED = "cash_received", "Cash received"
        ONLINE_INITIATED = "online_initiated", "Online payment started"
        ONLINE_VERIFIED = "online_verified", "Online payment verified"
        ONLINE_FAILED = "online_failed", "Online payment failed"
        REFUND = "refund", "Refund"

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="transactions")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    gateway = models.CharField(max_length=40, blank=True)
    reference = models.CharField(max_length=120, blank=True, db_index=True)
    raw_response = models.JSONField(default=dict, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gateway", "reference"], condition=~models.Q(reference=""), name="unique_gateway_reference"
            )
        ]
