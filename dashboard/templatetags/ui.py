from decimal import Decimal

from django import template
from django.conf import settings
from django.utils.html import format_html

register = template.Library()

STATUS_TONE = {
    "submitted": "primary", "accepted": "primary", "quotation_sent": "warning", "confirmed": "primary",
    "printing": "primary", "ready": "success", "completed": "neutral", "rejected": "danger",
    "cancelled": "neutral", "draft": "neutral",
    # payments
    "pending": "warning", "paid": "success", "failed": "danger", "refunded": "neutral", "void": "neutral",
    # complaints
    "open": "warning", "in_progress": "primary", "resolved": "success",
}


@register.simple_tag
def status_badge(value, label):
    return format_html('<span class="status status-{}">{}</span>', STATUS_TONE.get(value, "neutral"), label)


@register.filter
def money(value):
    if value in (None, ""):
        return "—"
    try:
        value = Decimal(value)
    except Exception:
        return value
    return f"{settings.CURRENCY_SYMBOL}{value:,.2f}"


@register.filter
def filesize(value):
    value = int(value or 0)
    if value < 1024 * 1024:
        return f"{max(1, round(value / 1024))} KB"
    return f"{value / (1024 * 1024):.1f} MB"


@register.simple_tag(takes_context=True)
def active(context, *prefixes):
    path = context["request"].path
    return "active" if any(path.startswith(p) for p in prefixes) else ""


@register.simple_tag(takes_context=True)
def url_replace(context, **kwargs):
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        q[k] = v
    return q.urlencode()
