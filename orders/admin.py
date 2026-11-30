from django.contrib import admin

from .models import Complaint, OrderStatusHistory, PageInstruction, PrintOrder, PrintSettings, Quotation


class HistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    readonly_fields = ["from_status", "to_status", "changed_by", "note", "created_at"]
    can_delete = False


@admin.register(PrintOrder)
class PrintOrderAdmin(admin.ModelAdmin):
    list_display = ["order_number", "student", "shop", "status", "estimated_total", "final_total", "submitted_at"]
    list_filter = ["status", "shop"]
    search_fields = ["order_number", "student__email"]
    inlines = [HistoryInline]


class InstructionInline(admin.TabularInline):
    model = PageInstruction
    extra = 0


@admin.register(PrintSettings)
class PrintSettingsAdmin(admin.ModelAdmin):
    inlines = [InstructionInline]


admin.site.register(Quotation)
admin.site.register(Complaint)
