from django.contrib import admin

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ["original_name", "owner", "order", "page_count", "uploaded_at", "file_deleted_at"]
    readonly_fields = ["sha256", "file"]
