from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(check):
    """Require login and that `check(user)` is true; otherwise 403."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not check(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


student_required = role_required(lambda u: u.is_student)
admin_required = role_required(lambda u: u.is_campus_admin)


def shopkeeper_required(view):
    """Shopkeeper with an assigned, existing shop. Passes `shop` to the view."""

    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_shopkeeper:
            raise PermissionDenied
        shop = request.user.shop
        if shop is None:
            messages.warning(request, "Your account is not linked to a shop yet. Please contact the administrator.")
            return redirect("dashboard:unassigned")
        return view(request, shop, *args, **kwargs)

    return wrapped
