"""Shopkeeper portal. Every query is scoped to the shopkeeper's own shop.

Designed for speed: each order in the list has its files and its one next-step
button right there (Start printing → Ready → Collected).
"""
from datetime import datetime, time

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import shopkeeper_required
from payments.models import Payment
from pricing.forms import ShopPricingForm
from pricing.models import ShopPricing
from shops.forms import AvailabilityForm, ShopSettingsForm

from . import services
from .forms import PriceChangeForm, RejectForm
from .models import OrderStatusHistory, PrintOrder

S = PrintOrder.Status

TABS = [
    ("new", "New", [S.SUBMITTED]),
    ("printing", "Printing", [S.PRINTING]),
    ("ready", "Ready", [S.READY]),
    ("done", "History", [S.COMPLETED, S.CANCELLED, S.REJECTED]),
]
TAB_STATUSES = {key: statuses for key, _, statuses in TABS}
ACTIONS = {  # status -> (action, button label)
    S.SUBMITTED: ("print", "Start printing"),
    S.PRINTING: ("ready", "Ready"),
    S.READY: ("collected", "Collected"),
}


def _shop_orders(shop):
    return PrintOrder.objects.filter(shop=shop).exclude(status=S.DRAFT)


def _tab_counts(shop):
    agg = _shop_orders(shop).aggregate(**{k: Count("id", filter=Q(status__in=st)) for k, _, st in TABS})
    return [{"key": k, "label": label, "count": agg[k]} for k, label, _ in TABS]


def _summary(order):
    """One line describing what to print, e.g. '12 pages · 2 copies · Colour p.1 · Double-sided · Stapled'."""
    parts = []
    for doc in order.documents.all():
        ps = doc.settings
        instr = [(pi.start_page, pi.end_page, pi.is_colour) for pi in ps.page_instructions.all()]
        colour = [i for i in instr if i[2]]
        pages = sum(e - s + 1 for s, e, _ in instr)
        bits = [f"{pages} page{'s' if pages != 1 else ''}"]
        if ps.copies > 1:
            bits.append(f"{ps.copies} copies")
        if colour and len(colour) == len(instr):
            bits.append("Colour")
        elif colour:
            bits.append("Colour pages " + ", ".join(str(s) if s == e else f"{s}–{e}" for s, e, _ in colour))
        else:
            bits.append("B&W")
        if ps.double_sided:
            bits.append("Double-sided")
        if ps.paper_size != "A4":
            bits.append(ps.get_paper_size_display())
        if ps.binding != "none":
            bits.append(ps.get_binding_display())
        parts.append((doc, " · ".join(bits)))
    return parts


@shopkeeper_required
def dashboard(request, shop):
    tab = request.GET.get("tab", "new")
    if tab not in TAB_STATUSES:
        tab = "new"
    qs = (_shop_orders(shop).filter(status__in=TAB_STATUSES[tab])
          .select_related("student", "student__student_profile", "payment")
          .prefetch_related("documents__settings__page_instructions"))
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(order_number__icontains=q) | Q(student__first_name__icontains=q)
                       | Q(student__last_name__icontains=q) | Q(student__email__icontains=q)
                       | Q(student__student_profile__usn__icontains=q))
    qs = qs.order_by("-updated_at" if tab == "done" else "submitted_at")[:100]
    orders = [{"o": o, "files": _summary(o), "action": ACTIONS.get(o.status)} for o in qs]

    start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    stats = {
        "received": _shop_orders(shop).filter(submitted_at__gte=start).count(),
        "completed": OrderStatusHistory.objects.filter(order__shop=shop, to_status=S.COMPLETED,
                                                       created_at__gte=start).count(),
        "collected": Payment.objects.filter(order__shop=shop, status=Payment.Status.PAID,
                                            paid_at__gte=start).aggregate(t=Sum("amount"))["t"] or 0,
    }
    return render(request, "shopkeeper/dashboard.html", {
        "shop": shop, "tabs": _tab_counts(shop), "tab": tab, "orders": orders, "q": q, "stats": stats,
        "has_pricing": hasattr(shop, "pricing"),
        "latest_number": _shop_orders(shop).order_by("-submitted_at").values_list("order_number", flat=True).first(),
    })


@shopkeeper_required
def summary(request, shop):
    """Polling endpoint for the 'new orders' banner."""
    return JsonResponse({
        "tabs": {t["key"]: t["count"] for t in _tab_counts(shop)},
        "latest": _shop_orders(shop).order_by("-submitted_at").values_list("order_number", flat=True).first(),
    })


@shopkeeper_required
@require_POST
def update_availability(request, shop):
    form = AvailabilityForm(request.POST, instance=shop)
    if form.is_valid():
        form.save()
        messages.success(request, "Shop is now " + ("open for orders." if shop.is_accepting_orders else "paused. Students can’t send new orders."))
    return redirect("shopkeeper:dashboard")


def _get_order(shop, number):
    return get_object_or_404(
        _shop_orders(shop).select_related("student", "student__student_profile", "payment"), order_number=number
    )


@shopkeeper_required
def order_detail(request, shop, number):
    order = _get_order(shop, number)
    request.user.notifications.filter(order=order, is_read=False).update(is_read=True)
    docs = order.documents.select_related("settings").prefetch_related("settings__page_instructions")
    return render(request, "shopkeeper/order_detail.html", {
        "shop": shop, "order": order, "documents": docs, "files": _summary(order),
        "action": ACTIONS.get(order.status), "history": order.history.select_related("changed_by"),
        "price_form": PriceChangeForm(initial={"amount": order.final_total}), "reject_form": RejectForm(),
        "can_reject": order.status in (S.SUBMITTED, S.PRINTING),
        "can_change_price": order.status in (S.SUBMITTED, S.PRINTING, S.READY),
    })


@shopkeeper_required
@require_POST
def order_action(request, shop, number, action):
    order = _get_order(shop, number)
    user = request.user
    try:
        if action == "print":
            services.start_printing(order.pk, user)
            msg = f"{number}: printing."
        elif action == "ready":
            services.mark_ready(order.pk, user)
            msg = f"{number}: ready. The student has been told."
        elif action == "collected":
            services.mark_collected(order.pk, user)
            msg = f"{number}: collected and paid."
        elif action == "reject":
            services.reject_order(order.pk, user, request.POST.get("reason", ""))
            msg = f"{number}: rejected. The student has been told."
        elif action == "price":
            form = PriceChangeForm(request.POST)
            if not form.is_valid():
                raise services.OrderActionError("Enter a valid amount and a reason.")
            services.change_price(order.pk, user, form.cleaned_data["amount"], form.cleaned_data["note"])
            msg = "Price updated. The student has been told."
        else:
            raise services.OrderActionError("Unknown action.")
        messages.success(request, msg)
    except services.OrderActionError as e:
        messages.error(request, str(e))
    back = request.POST.get("back", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("shopkeeper:order", number=number)


@shopkeeper_required
def pricing(request, shop):
    instance = getattr(shop, "pricing", None) or ShopPricing(shop=shop)
    form = ShopPricingForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Prices saved.")
        return redirect("shopkeeper:pricing")
    return render(request, "shopkeeper/pricing.html", {"shop": shop, "form": form, "is_new": instance.pk is None})


@shopkeeper_required
def shop_settings(request, shop):
    form = ShopSettingsForm(request.POST or None, instance=shop)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Shop details saved.")
        return redirect("shopkeeper:settings")
    return render(request, "shopkeeper/settings.html", {"shop": shop, "form": form})
