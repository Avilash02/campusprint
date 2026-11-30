import logging

from django.db import transaction
from django.utils import timezone

from .models import Payment, PaymentTransaction

log = logging.getLogger("campusprint.payments")


class PaymentError(Exception):
    pass


def ensure_payment(order):
    payment, _ = Payment.objects.get_or_create(order=order, defaults={"method": order.payment_method})
    return payment


@transaction.atomic
def record_cash_payment(order, user):
    payment = Payment.objects.select_for_update().get(order=order)
    if payment.method != "cash":
        raise PaymentError("This order is set to online payment.")
    if payment.status == Payment.Status.PAID:
        return payment  # idempotent
    amount = order.amount_due
    if amount is None:
        raise PaymentError("There is no confirmed amount to collect.")
    payment.status = Payment.Status.PAID
    payment.amount = amount
    payment.paid_at = timezone.now()
    payment.save()
    PaymentTransaction.objects.create(
        payment=payment, kind=PaymentTransaction.Kind.CASH_RECEIVED, amount=amount, recorded_by=user
    )
    return payment


@transaction.atomic
def apply_gateway_result(result, gateway_name):
    """Mark an online payment paid ONLY after server-side verification succeeded."""
    tx = (
        PaymentTransaction.objects.select_for_update()
        .select_related("payment")
        .filter(gateway=gateway_name, reference=result.reference, kind=PaymentTransaction.Kind.ONLINE_INITIATED)
        .first()
    )
    if tx is None:
        raise PaymentError("Unknown payment reference.")
    payment = tx.payment
    if not result.verified:
        PaymentTransaction.objects.create(
            payment=payment, kind=PaymentTransaction.Kind.ONLINE_FAILED, amount=tx.amount,
            gateway=gateway_name, raw_response=result.raw or {},
        )
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
        return payment
    if result.amount is None or result.amount != payment.order.amount_due:
        log.warning("Amount mismatch for %s: gateway=%s due=%s", payment.order, result.amount, payment.order.amount_due)
        raise PaymentError("Verified amount does not match the amount due.")
    if payment.status != Payment.Status.PAID:
        payment.status = Payment.Status.PAID
        payment.amount = result.amount
        payment.paid_at = timezone.now()
        payment.save()
        PaymentTransaction.objects.create(
            payment=payment, kind=PaymentTransaction.Kind.ONLINE_VERIFIED, amount=result.amount,
            gateway=gateway_name, reference=f"{result.reference}:verified", raw_response=result.raw or {},
        )
    return payment


def void_if_unpaid(order):
    Payment.objects.filter(order=order, status__in=[Payment.Status.PENDING, Payment.Status.FAILED]).update(
        status=Payment.Status.VOID, updated_at=timezone.now()
    )
