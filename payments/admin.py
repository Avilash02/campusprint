from django.contrib import admin

from .models import Payment, PaymentTransaction


class TxInline(admin.TabularInline):
    model = PaymentTransaction
    extra = 0
    readonly_fields = [f.name for f in PaymentTransaction._meta.fields]
    can_delete = False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["order", "method", "status", "amount", "paid_at"]
    list_filter = ["method", "status"]
    inlines = [TxInline]
