"""Student-facing views: the one-page order form, tracking, history and help."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import student_required
from documents.models import Document
from payments.gateways import get_gateway, online_payments_enabled
from payments.models import PaymentTransaction
from pricing.services import estimate
from shops.models import Shop

from . import services
from .forms import ComplaintForm, OrderForm, UploadForm
from .models import PrintOrder

S = PrintOrder.Status


def _draft_or_none(user):
    return PrintOrder.objects.filter(student=user, status=S.DRAFT).select_related("shop").first()


def _per_doc(data, docs):
    return {d.pk: {"page_range": data.get(f"range_{d.pk}", ""), "colour_pages": data.get(f"colour_{d.pk}", "")}
            for d in docs}


def _shop_options(draft, jobs=None):
    """Every visible shop with its price for this order (None if it can't take orders)."""
    options = []
    for shop in Shop.objects.visible().select_related("pricing"):
        price = None
        if hasattr(shop, "pricing") and draft.documents.exists():
            price = estimate(shop.pricing, jobs).total if jobs is not None else services.estimate_for(draft, shop).total
        options.append({"shop": shop, "price": price, "open": shop.can_take_orders,
                        "pending": shop.pending_order_count(), "turnaround": shop.approx_turnaround_minutes()})
    return options


# ------------------------------------------------------------ Order page --

@student_required
def new_order(request):
    """The whole order on one page: files, settings, shop, price, submit."""
    shop = None
    token = request.GET.get("shop")
    if token:
        shop = Shop.objects.visible().filter(qr_token=token).first()
        if shop is None:
            messages.warning(request, "That shop QR code is no longer valid. Please choose a shop below.")
    draft = services.get_or_create_draft(request.user, shop=shop)
    docs = list(draft.documents.select_related("settings"))
    open_shops = Shop.objects.open_for_orders().filter(pricing__isnull=False)
    doc_errors = {}

    if request.method == "POST":
        form = OrderForm(request.POST, shops=open_shops)
        if not docs:
            messages.error(request, "Add at least one file first.")
        elif form.is_valid():
            common = {k: form.cleaned_data[k] for k in services.COMMON_FIELDS}
            jobs, doc_errors = services.plan_jobs(draft, common, _per_doc(request.POST, docs))
            if not doc_errors:
                services.save_plan(jobs)
                draft.shop = form.cleaned_data["shop"]
                draft.instructions = form.cleaned_data["instructions"]
                draft.save(update_fields=["shop", "instructions", "updated_at"])
                try:
                    order = services.submit_order(draft.pk, request.user)
                except services.OrderActionError as e:
                    messages.error(request, str(e))
                else:
                    messages.success(request, f"Order sent to {order.shop.name}. We’ll tell you when it’s ready.")
                    return redirect("orders:detail", number=order.order_number)
    else:
        first = docs[0].settings if docs else None
        initial = {"shop": draft.shop_id, "instructions": draft.instructions}
        if first:
            initial.update(copies=first.copies, colour_mode=first.colour_mode, paper_size=first.paper_size,
                           double_sided="True" if first.double_sided else "False", binding=first.binding)
        if initial["shop"] is None and open_shops.count() == 1:
            initial["shop"] = open_shops.first().pk
        form = OrderForm(initial=initial, shops=open_shops)

    data = request.POST if request.method == "POST" else None
    rows = []
    for d in docs:
        rows.append({
            "doc": d, "error": doc_errors.get(d.pk),
            "page_range": data.get(f"range_{d.pk}", "") if data else d.settings.page_range,
            "colour_pages": data.get(f"colour_{d.pk}", "") if data else d.settings.colour_pages,
        })
    return render(request, "orders/new.html", {
        "draft": draft, "rows": rows, "form": form, "upload_form": UploadForm(),
        "options": _shop_options(draft),
        "has_page_options": any(r["page_range"] or r["colour_pages"] for r in rows) or bool(doc_errors),
    })


@student_required
@require_POST
def upload(request):
    draft = services.get_or_create_draft(request.user)
    form = UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Choose at least one file to upload.")
    else:
        added = 0
        for f in form.cleaned_data["files"]:
            try:
                services.add_document(draft, f)
                added += 1
            except ValidationError as e:
                messages.error(request, " ".join(e.messages))
        if added:
            messages.success(request, f"{added} file{'s' if added > 1 else ''} added.")
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})  # the page reloads itself and shows the messages
    return redirect("orders:new")


@student_required
@require_POST
def live_prices(request):
    """Price of the current settings at every shop. Used to update prices as the student changes options."""
    draft = _draft_or_none(request.user)
    if draft is None or not draft.documents.exists():
        return JsonResponse({"prices": {}, "errors": {}})
    form = OrderForm(request.POST, shops=Shop.objects.none())
    del form.fields["shop"]  # prices are calculated for every shop
    if not form.is_valid():
        return JsonResponse({"prices": {}, "errors": {}, "invalid": True})
    common = {k: form.cleaned_data[k] for k in services.COMMON_FIELDS}
    docs = list(draft.documents.all())
    planned, errors = services.plan_jobs(draft, common, _per_doc(request.POST, docs))
    if errors:
        return JsonResponse({"prices": {}, "errors": {str(k): v for k, v in errors.items()}})
    jobs = [p[-1] for p in planned]
    prices = {}
    for shop in Shop.objects.visible().select_related("pricing"):
        if hasattr(shop, "pricing"):
            prices[str(shop.pk)] = str(estimate(shop.pricing, jobs).total)
    return JsonResponse({"prices": prices, "errors": {}})


@student_required
@require_POST
def remove_document(request, pk):
    draft = _draft_or_none(request.user)
    doc = get_object_or_404(Document, pk=pk, owner=request.user)
    try:
        if draft is None:
            raise ValidationError("Files can only be removed before the order is submitted.")
        services.remove_document(draft, doc)
        messages.success(request, f"Removed “{doc.original_name}”.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("orders:new")


# -------------------------------------------------------------- Tracking --

def _student_order(request, number):
    return get_object_or_404(
        PrintOrder.objects.select_related("shop", "payment").exclude(status=S.DRAFT),
        order_number=number, student=request.user,
    )


@student_required
def order_detail(request, number):
    order = _student_order(request, number)
    request.user.notifications.filter(order=order, is_read=False).update(is_read=True)
    docs = order.documents.select_related("settings").prefetch_related("settings__page_instructions")
    return render(request, "orders/detail.html", {
        "order": order, "documents": docs, "history": order.history.select_related("changed_by"),
        "price_change": order.quotations.first(), "can_cancel": services.student_can_cancel(order),
        "timeline": _timeline(order), "online_enabled": online_payments_enabled(),
    })


def _timeline(order):
    steps = [S.SUBMITTED, S.PRINTING, S.READY, S.COMPLETED]
    if order.status not in steps:
        return None
    current = steps.index(order.status)
    labels = ["Sent", "Printing", "Ready", "Collected"]
    return [{"label": label, "done": i <= current} for i, label in enumerate(labels)]


@student_required
@require_POST
def cancel_order(request, number):
    order = _student_order(request, number)
    try:
        services.cancel_by_student(order.pk, request.user)
        messages.success(request, f"Order {number} cancelled.")
    except services.OrderActionError as e:
        messages.error(request, str(e))
    return redirect("orders:detail", number=number)


@student_required
@require_POST
def pay_online(request, number):
    """Start an online payment. Only reachable when a gateway is configured; the
    payment is marked paid exclusively by the verified gateway callback."""
    order = _student_order(request, number)
    gateway = get_gateway()
    if gateway is None or order.payment_method != "online" or order.status not in (S.SUBMITTED, S.PRINTING, S.READY):
        return HttpResponseBadRequest("Online payment is not available for this order.")
    payment = order.payment
    if payment.status == "paid":
        messages.info(request, "This order is already paid.")
        return redirect("orders:detail", number=number)
    try:
        checkout_ = gateway.create_checkout(payment, request.build_absolute_uri(reverse("orders:detail", args=[number])))
    except Exception:
        messages.error(request, "We couldn’t reach the payment provider. Please try again or pay cash at collection.")
        return redirect("orders:detail", number=number)
    PaymentTransaction.objects.create(
        payment=payment, kind=PaymentTransaction.Kind.ONLINE_INITIATED, amount=order.amount_due,
        gateway=gateway.name, reference=checkout_.reference, recorded_by=request.user,
    )
    return redirect(checkout_.redirect_url)


@student_required
def order_history(request):
    qs = PrintOrder.objects.filter(student=request.user).exclude(status=S.DRAFT).select_related("shop", "payment")
    flt = request.GET.get("show", "all")
    if flt == "active":
        qs = qs.filter(status__in=PrintOrder.ACTIVE_STATUSES)
    elif flt == "past":
        qs = qs.filter(status__in=PrintOrder.CLOSED_STATUSES)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "orders/history.html", {"page": page, "show": flt})


# ------------------------------------------------------------ Complaints --

@student_required
def complaints(request):
    form = ComplaintForm(request.POST or None, student=request.user, initial={"order": request.GET.get("order")})
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        c.student = request.user
        c.save()
        from accounts.models import User
        from notifications.services import notify_many

        notify_many(User.objects.filter(role=User.Role.ADMIN, is_active=True), "New complaint",
                    f"{request.user}: {c.subject}", kind="complaint",
                    link=reverse("dashboard:admin_complaint", args=[c.pk]))
        messages.success(request, "Your complaint was sent to the administrator.")
        return redirect("orders:complaints")
    return render(request, "orders/complaints.html", {
        "form": form, "complaints": request.user.complaints.select_related("order"),
    })
