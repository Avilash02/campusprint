"""Order business logic. Views call these functions; they never change status directly.

Flow (kept deliberately short):

    New ──► Printing ──► Ready ──► Collected
     │          │
     ├──────────┴──► Rejected   (by the shop, with a reason)
     └──► Cancelled             (by the student, only while still New)

The price the student sees when submitting is the price. The shop may change it
(with a reason) before the order is collected; the student is notified.
"""
import logging
import string
import secrets
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from documents.models import Document
from documents.validation import validate_upload
from notifications.services import notify, notify_many
from payments.services import ensure_payment, record_cash_payment, void_if_unpaid
from pricing.services import PrintJob, estimate, money

from .models import OrderStatusHistory, PageInstruction, PrintOrder, PrintSettings, Quotation
from .pagespec import build_instructions

log = logging.getLogger("campusprint.orders")
S = PrintOrder.Status


class OrderActionError(Exception):
    """A user-facing reason why an action is not allowed right now."""


ALLOWED_TRANSITIONS = {
    S.DRAFT: {S.SUBMITTED},
    S.SUBMITTED: {S.PRINTING, S.REJECTED, S.CANCELLED},
    S.PRINTING: {S.READY, S.REJECTED},
    S.READY: {S.COMPLETED},
}

STUDENT_MESSAGES = {
    S.PRINTING: ("Printing started", "{shop} is printing order {num}."),
    S.READY: ("Ready to collect", "Order {num} is ready at {shop}. Pay {amount} at the counter."),
    S.REJECTED: ("Order rejected", "{shop} could not print order {num}. {reason}"),
}

COMMON_FIELDS = ["copies", "paper_size", "double_sided", "colour_mode", "binding"]


# ---------------------------------------------------------------------------
# Draft (the order page before submitting)
# ---------------------------------------------------------------------------

def get_or_create_draft(student, shop=None):
    draft = PrintOrder.objects.filter(student=student, status=S.DRAFT).first()
    if draft is None:
        try:
            with transaction.atomic():
                draft = PrintOrder.objects.create(student=student, status=S.DRAFT, shop=shop)
        except IntegrityError:  # concurrent request created it
            draft = PrintOrder.objects.get(student=student, status=S.DRAFT)
    elif shop is not None and draft.shop_id != shop.pk:
        draft.shop = shop
        draft.save(update_fields=["shop", "updated_at"])
    return draft


@transaction.atomic
def add_document(draft, uploaded_file):
    if not draft.is_draft:
        raise ValidationError("This order has already been submitted.")
    if draft.documents.count() >= settings.MAX_DOCUMENTS_PER_ORDER:
        raise ValidationError(f"You can add up to {settings.MAX_DOCUMENTS_PER_ORDER} documents per order.")
    info = validate_upload(uploaded_file)
    if draft.documents.filter(sha256=info.sha256).exists():
        raise ValidationError(f"“{uploaded_file.name}” is already in this order.")
    doc = Document(
        owner=draft.student, order=draft, original_name=uploaded_file.name[:255], kind=info.kind,
        content_type=info.content_type, size_bytes=uploaded_file.size, page_count=info.page_count,
        sha256=info.sha256,
    )
    doc.file.save(uploaded_file.name, uploaded_file, save=False)
    try:
        doc.save()
    except Exception:
        doc.file.delete(save=False)
        raise
    ps = PrintSettings.objects.create(document=doc)
    _write_instructions(ps)
    draft.save(update_fields=["updated_at"])
    return doc


@transaction.atomic
def remove_document(draft, document):
    if not draft.is_draft or document.order_id != draft.pk:
        raise ValidationError("Documents can only be removed before the order is submitted.")
    document.file.delete(save=False)
    document.delete()


def _write_instructions(ps, instructions=None):
    doc = ps.document
    if instructions is None:
        instructions = build_instructions(doc.page_count, ps.page_range, ps.colour_mode, ps.colour_pages)
    ps.page_instructions.all().delete()
    PageInstruction.objects.bulk_create(
        [PageInstruction(settings=ps, start_page=s, end_page=e, is_colour=c) for s, e, c in instructions]
    )


def plan_jobs(draft, common, per_doc):
    """Turn the order page's settings into print jobs WITHOUT saving anything.

    common:  copies, paper_size, double_sided, colour_mode, binding (same for every file)
    per_doc: {document_id: {"page_range": str, "colour_pages": str}}
    Returns (jobs, errors) where errors maps document_id -> message.
    """
    jobs, errors = [], {}
    for doc in draft.documents.all():
        extra = per_doc.get(doc.pk, {})
        page_range = (extra.get("page_range") or "").strip()
        colour_pages = (extra.get("colour_pages") or "").strip() if common["colour_mode"] == "custom" else ""
        mode = common["colour_mode"]
        if mode == "custom" and doc.page_count == 1:
            mode = "colour" if colour_pages else "bw"
        try:
            instructions = build_instructions(doc.page_count, page_range, mode, colour_pages)
        except ValidationError as e:
            errors[doc.pk] = " ".join(e.messages)
            continue
        jobs.append((doc, page_range, colour_pages, mode, PrintJob(
            name=doc.original_name, instructions=instructions, copies=common["copies"],
            paper_size=common["paper_size"], double_sided=common["double_sided"], binding=common["binding"],
        )))
    return jobs, errors


@transaction.atomic
def save_plan(jobs):
    for doc, page_range, colour_pages, mode, job in jobs:
        ps = doc.settings
        ps.copies, ps.paper_size, ps.double_sided, ps.binding = job.copies, job.paper_size, job.double_sided, job.binding
        ps.colour_mode, ps.page_range, ps.colour_pages = mode, page_range, colour_pages
        ps.full_clean()
        ps.save()
        _write_instructions(ps, job.instructions)


def jobs_for_order(order):
    jobs = []
    for doc in order.documents.select_related("settings").prefetch_related("settings__page_instructions"):
        ps = doc.settings
        instructions = [(pi.start_page, pi.end_page, pi.is_colour) for pi in ps.page_instructions.all()]
        jobs.append(PrintJob(
            name=doc.original_name, instructions=instructions, copies=ps.copies, paper_size=ps.paper_size,
            double_sided=ps.double_sided, binding=ps.binding,
        ))
    return jobs


def estimate_for(order, shop=None):
    shop = shop or order.shop
    if shop is None or not hasattr(shop, "pricing"):
        return None
    return estimate(shop.pricing, jobs_for_order(order))


# ---------------------------------------------------------------------------
# Submission
# ---------------------------------------------------------------------------

def _new_order_number():
    alphabet = string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"
    for _ in range(10):
        candidate = f"CP{timezone.localdate():%y%m%d}-{''.join(secrets.choice(alphabet) for _ in range(4))}"
        if not PrintOrder.objects.filter(order_number=candidate).exists():
            return candidate
    raise RuntimeError("Could not allocate an order number.")


def _record(order, old, new, user, note=""):
    OrderStatusHistory.objects.create(order=order, from_status=old, to_status=new, changed_by=user, note=note)


def submit_order(order_id, student):
    """Submit a draft. Safe against double-clicks: only the first call succeeds."""
    with transaction.atomic():
        order = (PrintOrder.objects.select_for_update(of=("self",)).select_related("shop")
                 .get(pk=order_id, student=student))
        if order.status != S.DRAFT:
            raise OrderActionError("This order was already submitted.")
        if not order.documents.exists():
            raise OrderActionError("Add at least one document.")
        shop = order.shop
        if shop is None:
            raise OrderActionError("Choose a print shop.")
        if not shop.can_take_orders:
            raise OrderActionError(f"{shop.name} is not taking orders right now. Please choose another shop.")
        if order.payment_method == PrintOrder.PaymentMethod.ONLINE:
            from payments.gateways import online_payments_enabled

            if not online_payments_enabled():
                order.payment_method = PrintOrder.PaymentMethod.CASH
        est = estimate_for(order)  # always recomputed on the server
        order.estimated_total = est.total
        order.final_total = est.total
        order.estimate_breakdown = est.as_dict()
        order.order_number = _new_order_number()
        order.submitted_at = timezone.now()
        order.status = S.SUBMITTED
        order.save()
        _record(order, S.DRAFT, S.SUBMITTED, student)
        payment = ensure_payment(order)
        payment.amount = order.final_total
        payment.save(update_fields=["amount"])
        notify_many(
            [sp.user for sp in shop.shopkeepers.select_related("user").filter(user__is_active=True)],
            "New order", f"{order.order_number} from {student} ({student.usn}) · {settings.CURRENCY_SYMBOL}{order.final_total}",
            order=order, kind="new_order", link=reverse("shopkeeper:order", args=[order.order_number]),
        )
    return order


# ---------------------------------------------------------------------------
# Status changes
# ---------------------------------------------------------------------------

def _lock(order_id):
    return PrintOrder.objects.select_for_update(of=("self",)).select_related("shop", "student").get(pk=order_id)


def _change(order, new, user, note=""):
    old = order.status
    if new not in ALLOWED_TRANSITIONS.get(old, set()):
        raise OrderActionError(f"This order is already {order.get_status_display().lower()}. Please refresh the page.")
    order.status = new
    if new in PrintOrder.CLOSED_STATUSES:
        order.closed_at = timezone.now()
    order.save()
    _record(order, old, new, user, note)
    if new in STUDENT_MESSAGES:
        title, msg = STUDENT_MESSAGES[new]
        notify(
            order.student, title,
            msg.format(shop=order.shop.name, num=order.order_number, reason=order.rejection_reason,
                       amount=f"{settings.CURRENCY_SYMBOL}{order.amount_due}").strip(),
            order=order, kind=new, link=reverse("orders:detail", args=[order.order_number]),
        )
    if new in (S.REJECTED, S.CANCELLED):
        void_if_unpaid(order)


def _check_shop(order, user):
    if not user.is_shopkeeper or user.shop is None or order.shop_id != user.shop.pk:
        raise OrderActionError("You can only manage orders for your own shop.")


def _check_student(order, user):
    if order.student_id != user.pk:
        raise OrderActionError("This is not your order.")


@transaction.atomic
def start_printing(order_id, user):
    order = _lock(order_id)
    _check_shop(order, user)
    _change(order, S.PRINTING, user)
    return order


@transaction.atomic
def mark_ready(order_id, user):
    order = _lock(order_id)
    _check_shop(order, user)
    _change(order, S.READY, user)
    return order


@transaction.atomic
def mark_collected(order_id, user):
    """Student picked up the prints. For cash orders this also records the payment."""
    order = _lock(order_id)
    _check_shop(order, user)
    if order.status != S.READY:
        raise OrderActionError("Only orders that are ready can be marked as collected.")
    from payments.models import Payment

    payment = ensure_payment(order)
    if payment.method == "cash":
        record_cash_payment(order, user)
    elif payment.status != Payment.Status.PAID:
        raise OrderActionError("The online payment for this order has not been verified yet.")
    _change(order, S.COMPLETED, user)
    return order


@transaction.atomic
def reject_order(order_id, user, reason):
    order = _lock(order_id)
    _check_shop(order, user)
    reason = (reason or "").strip()[:300]
    if not reason:
        raise OrderActionError("Please give the student a reason.")
    order.rejection_reason = reason
    _change(order, S.REJECTED, user, note=reason)
    return order


def student_can_cancel(order):
    return order.status == S.SUBMITTED


@transaction.atomic
def cancel_by_student(order_id, user):
    order = _lock(order_id)
    _check_student(order, user)
    if not student_can_cancel(order):
        raise OrderActionError("The shop has already started on this order, so it can’t be cancelled.")
    _change(order, S.CANCELLED, user, note="Cancelled by student")
    for sp in order.shop.shopkeepers.select_related("user"):
        notify(sp.user, "Order cancelled", f"{order.order_number} was cancelled by the student.", order=order,
               kind="cancelled", link=reverse("shopkeeper:order", args=[order.order_number]))
    return order


@transaction.atomic
def change_price(order_id, user, amount, note):
    """Shop sets a different price (e.g. extra pages, damaged file). A reason is required."""
    order = _lock(order_id)
    _check_shop(order, user)
    if order.status not in (S.SUBMITTED, S.PRINTING, S.READY):
        raise OrderActionError("The price can’t be changed for this order any more.")
    try:
        amount = money(Decimal(str(amount)))
    except (InvalidOperation, TypeError, ValueError):
        raise OrderActionError("Enter a valid amount.")
    if amount < 0 or amount > Decimal("100000"):
        raise OrderActionError("Enter a valid amount.")
    note = (note or "").strip()[:300]
    if not note:
        raise OrderActionError("Tell the student why the price changed.")
    Quotation.objects.create(order=order, amount=amount, system_estimate=order.estimated_total, note=note,
                             created_by=user)
    order.final_total = amount
    order.save(update_fields=["final_total", "updated_at"])
    _record(order, order.status, order.status, user, f"Price changed to {settings.CURRENCY_SYMBOL}{amount}: {note}")
    from payments.models import Payment

    Payment.objects.filter(order=order).exclude(status="paid").update(amount=amount)
    notify(order.student, "Price updated", f"Order {order.order_number} is now {settings.CURRENCY_SYMBOL}{amount}. {note}",
           order=order, kind="price", link=reverse("orders:detail", args=[order.order_number]))
    return order
