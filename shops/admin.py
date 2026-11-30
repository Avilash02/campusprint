from django.contrib import admin

from .models import Shop


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ["name", "location", "is_active", "is_accepting_orders"]
    list_filter = ["is_active", "is_accepting_orders"]
    search_fields = ["name", "location"]
    readonly_fields = ["qr_token"]
