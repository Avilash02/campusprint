"""Central administrator portal."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import admin_required
from accounts.forms import AssignShopForm, ShopkeeperCreateForm
from accounts.models import ShopkeeperProfile, User
from orders.forms import ComplaintResponseForm
from orders.models import Complaint, PrintOrder
from payments.models import Payment
from pricing.models import ShopPricing
from shops.forms import ShopAdminForm
from shops.models import Shop
from shops.qr import central_url, qr_png, shop_url
from notifications.services import notify

S = PrintOrder.Status


@admin_required
def admin_home(request):
    orders = PrintOrder.objects.exclude(status=S.DRAFT)
    stats = orders.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(status__in=PrintOrder.ACTIVE_STATUSES)),
        completed=Count("id", filter=Q(status=S.COMPLETED)),
        cancelled=Count("id", filter=Q(status__in=[S.CANCELLED, S.REJECTED])),
    )
    stats["revenue"] = Payment.objects.filter(status="paid").aggregate(t=Sum("amount"))["t"] or 0
    stats["students"] = User.objects.filter(role=User.Role.STUDENT).count()
    stats["open_complaints"] = Complaint.objects.exclude(status=Complaint.Status.RESOLVED).count()
    shops = Shop.objects.annotate(
        active_orders=Count("orders", filter=Q(orders__status__in=PrintOrder.ACTIVE_STATUSES)),
        completed_orders=Count("orders", filter=Q(orders__status=S.COMPLETED)),
    )
    return render(request, "admin_portal/home.html", {
        "stats": stats, "shops": shops,
        "recent": orders.select_related("shop", "student").order_by("-submitted_at")[:8],
    })


# ------------------------------------------------------------------ Shops --

@admin_required
def shop_list(request):
    shops = Shop.objects.prefetch_related("shopkeepers__user").select_related("pricing")
    unassigned = ShopkeeperProfile.objects.filter(shop__isnull=True).select_related("user")
    return render(request, "admin_portal/shops.html", {"shops": shops, "unassigned": unassigned})


@admin_required
def shop_form(request, pk=None):
    shop = get_object_or_404(Shop, pk=pk) if pk else None
    form = ShopAdminForm(request.POST or None, instance=shop)
    if request.method == "POST" and form.is_valid():
        shop = form.save()
        ShopPricing.objects.get_or_create(shop=shop)  # sensible default rates the shopkeeper can edit
        messages.success(request, f"Saved {shop.name}.")
        return redirect("dashboard:admin_shops")
    return render(request, "admin_portal/shop_form.html", {"form": form, "shop": shop})


@admin_required
@require_POST
def shop_toggle(request, pk):
    shop = get_object_or_404(Shop, pk=pk)
    shop.is_active = not shop.is_active
    shop.save(update_fields=["is_active", "updated_at"])
    messages.success(request, f"{shop.name} {'activated' if shop.is_active else 'deactivated'}.")
    return redirect("dashboard:admin_shops")


@admin_required
def shop_qr_page(request, pk):
    shop = get_object_or_404(Shop, pk=pk)
    return render(request, "admin_portal/shop_qr.html", {"shop": shop, "url": shop_url(shop)})


@admin_required
def shop_qr_png(request, pk):
    shop = get_object_or_404(Shop, pk=pk)
    resp = HttpResponse(qr_png(shop_url(shop)), content_type="image/png")
    if request.GET.get("download"):
        safe = "".join(ch if ch.isalnum() else "-" for ch in shop.name).strip("-").lower()
        resp["Content-Disposition"] = f'attachment; filename="campusprint-{safe}-qr.png"'
    return resp


@admin_required
@require_POST
def shop_qr_regenerate(request, pk):
    shop = get_object_or_404(Shop, pk=pk)
    shop.regenerate_qr_token()
    messages.warning(request, f"New QR code generated for {shop.name}. Old printed codes no longer work.")
    return redirect("dashboard:admin_shop_qr", pk=pk)


@admin_required
def central_qr_page(request):
    return render(request, "admin_portal/central_qr.html", {"url": central_url()})


@admin_required
def central_qr_png(request):
    resp = HttpResponse(qr_png(central_url()), content_type="image/png")
    if request.GET.get("download"):
        resp["Content-Disposition"] = 'attachment; filename="campusprint-campus-qr.png"'
    return resp


# ----------------------------------------------------------------- People --

@admin_required
def shopkeeper_create(request):
    form = ShopkeeperCreateForm(request.POST or None, initial={"shop": request.GET.get("shop")})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"Shopkeeper account created for {user.email}.")
        return redirect("dashboard:admin_shops")
    return render(request, "admin_portal/form.html", {
        "form": form, "title": "Register shopkeeper", "back": "dashboard:admin_shops",
        "submit": "Create account",
    })


@admin_required
def shopkeeper_assign(request, pk):
    profile = get_object_or_404(ShopkeeperProfile.objects.select_related("user"), pk=pk)
    form = AssignShopForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{profile.user} assigned to {profile.shop or 'no shop'}.")
        return redirect("dashboard:admin_shops")
    return render(request, "admin_portal/form.html", {
        "form": form, "title": f"Assign shop · {profile.user}", "back": "dashboard:admin_shops",
        "submit": "Save",
    })


@admin_required
def student_list(request):
    q = request.GET.get("q", "").strip()
    qs = User.objects.filter(role=User.Role.STUDENT).select_related("student_profile").annotate(
        order_count=Count("print_orders", filter=~Q(print_orders__status=S.DRAFT))
    )
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                       | Q(student_profile__usn__icontains=q))
    page = Paginator(qs.order_by("-date_joined"), 30).get_page(request.GET.get("page"))
    return render(request, "admin_portal/students.html", {"page": page, "q": q})


@admin_required
@require_POST
def user_toggle_active(request, pk):
    user = get_object_or_404(User, pk=pk, role__in=[User.Role.STUDENT, User.Role.SHOPKEEPER])
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    messages.success(request, f"{user} {'reactivated' if user.is_active else 'deactivated'}.")
    back = request.POST.get("back", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("dashboard:admin_students")


# ----------------------------------------------------------------- Orders --

@admin_required
def order_list(request):
    qs = PrintOrder.objects.exclude(status=S.DRAFT).select_related("shop", "student__student_profile", "payment")
    status, shop, q = request.GET.get("status", ""), request.GET.get("shop", ""), request.GET.get("q", "").strip()
    if status:
        qs = qs.filter(status=status)
    if shop:
        qs = qs.filter(shop_id=shop)
    if q:
        qs = qs.filter(Q(order_number__icontains=q) | Q(student__email__icontains=q)
                       | Q(student__student_profile__usn__icontains=q))
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    return render(request, "admin_portal/orders.html", {
        "page": page, "statuses": [c for c in S.choices if c[0] != S.DRAFT], "shops": Shop.objects.all(),
        "f": {"status": status, "shop": shop, "q": q},
    })


@admin_required
def order_detail(request, number):
    order = get_object_or_404(
        PrintOrder.objects.exclude(status=S.DRAFT).select_related("shop", "student", "payment"), order_number=number
    )
    docs = order.documents.select_related("settings").prefetch_related("settings__page_instructions")
    return render(request, "admin_portal/order_detail.html", {
        "order": order, "documents": docs, "history": order.history.select_related("changed_by"),
        "price_changes": order.quotations.all(),
        "transactions": order.payment.transactions.all() if hasattr(order, "payment") else [],
    })


# ------------------------------------------------------------- Complaints --

@admin_required
def complaint_list(request):
    status = request.GET.get("status", "open")
    qs = Complaint.objects.select_related("student", "order")
    if status in dict(Complaint.Status.choices):
        qs = qs.filter(status=status)
    return render(request, "admin_portal/complaints.html", {
        "complaints": qs, "status": status, "statuses": Complaint.Status.choices,
    })


@admin_required
def complaint_detail(request, pk):
    c = get_object_or_404(Complaint.objects.select_related("student", "order"), pk=pk)
    form = ComplaintResponseForm(request.POST or None, instance=c)
    if request.method == "POST" and form.is_valid():
        old_response = Complaint.objects.get(pk=pk).admin_response
        form.save()
        if c.admin_response and c.admin_response != old_response:
            notify(c.student, "Update on your complaint", f"{c.subject}: {c.get_status_display()}",
                   kind="complaint", link="/orders/complaints/")
        messages.success(request, "Complaint updated.")
        return redirect("dashboard:admin_complaints")
    return render(request, "admin_portal/complaint_detail.html", {"c": c, "form": form})
