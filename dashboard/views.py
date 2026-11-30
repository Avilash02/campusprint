"""Landing page, role routing, student dashboard, QR entry point and error pages."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseServerError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.decorators import student_required
from orders.models import PrintOrder
from shops.models import Shop


def landing(request):
    """Target of the central campus QR code."""
    if request.user.is_authenticated:
        return redirect("dashboard:home")
    shops = Shop.objects.visible().select_related("pricing")
    return render(request, "dashboard/landing.html", {"shops": shops})


def shop_qr(request, token):
    """Target of an individual shop QR code: open the order page with the shop preselected."""
    shop = get_object_or_404(Shop.objects.visible(), qr_token=token)
    target = reverse("orders:new") + f"?shop={shop.qr_token}"
    if not request.user.is_authenticated:
        return render(request, "dashboard/shop_entry.html", {"shop": shop, "next": target})
    if not request.user.is_student:
        return redirect("dashboard:home")
    return redirect(target)


@login_required
def home(request):
    user = request.user
    if user.is_campus_admin:
        return redirect("dashboard:admin_home")
    if user.is_shopkeeper:
        return redirect("shopkeeper:dashboard")
    return student_dashboard(request)


@student_required
def student_dashboard(request):
    orders = PrintOrder.objects.filter(student=request.user).exclude(status="draft").select_related("shop", "payment")
    active = orders.filter(status__in=PrintOrder.ACTIVE_STATUSES).order_by("-submitted_at")
    recent = orders.filter(status__in=PrintOrder.CLOSED_STATUSES).order_by("-updated_at")[:5]
    draft = PrintOrder.objects.filter(student=request.user, status="draft").first()
    return render(request, "dashboard/student.html", {
        "active": active, "recent": recent, "draft": draft if draft and draft.documents.exists() else None,
    })


@login_required
def unassigned(request):
    return render(request, "dashboard/unassigned.html")


def error_403(request, exception=None):
    return render(request, "errors/error.html", {"code": 403, "title": "You don’t have access to this page"}, status=403)


def error_404(request, exception=None):
    return render(request, "errors/error.html", {"code": 404, "title": "Page not found"}, status=404)


def error_500(request):
    try:
        return render(request, "errors/error.html", {"code": 500, "title": "Something went wrong on our side"},
                      status=500)
    except Exception:  # never let the error page itself fail
        return HttpResponseServerError("<h1>Something went wrong</h1><p>Please try again in a moment.</p>")
