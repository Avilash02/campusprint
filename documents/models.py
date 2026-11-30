import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils import timezone


def private_storage():
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


def document_upload_path(instance, filename):
    ext = Path(filename).suffix.lower()
    now = timezone.now()
    # Random, unguessable name; the original name is stored separately for display only.
    return f"documents/{now:%Y/%m}/{uuid.uuid4().hex}{ext}"


class Document(models.Model):
    class Kind(models.TextChoices):
        PDF = "pdf", "PDF"
        IMAGE = "image", "Image"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="documents")
    order = models.ForeignKey("orders.PrintOrder", on_delete=models.CASCADE, related_name="documents")
    file = models.FileField(storage=private_storage, upload_to=document_upload_path, max_length=255)
    original_name = models.CharField(max_length=255)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    content_type = models.CharField(max_length=80)
    size_bytes = models.PositiveBigIntegerField()
    page_count = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64, db_index=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    file_deleted_at = models.DateTimeField(null=True, blank=True, help_text="Set when the file is purged by retention.")

    class Meta:
        ordering = ["uploaded_at"]
        indexes = [models.Index(fields=["owner", "uploaded_at"])]
        constraints = [
            models.UniqueConstraint(fields=["order", "sha256"], name="unique_file_per_order"),
        ]

    def __str__(self):
        return self.original_name

    @property
    def is_available(self):
        return self.file_deleted_at is None and bool(self.file)

    def delete_file(self):
        """Remove the stored bytes but keep the record for order history."""
        if self.file:
            self.file.delete(save=False)
        self.file_deleted_at = timezone.now()
        self.save(update_fields=["file", "file_deleted_at"])
