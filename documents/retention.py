"""Retention policy: delete files of closed orders after N days and abandoned drafts after N hours."""
import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from orders.models import PrintOrder

from .models import Document

log = logging.getLogger("campusprint.documents")


def purge_expired_documents(now=None):
    now = now or timezone.now()
    closed_cutoff = now - timedelta(days=settings.DOCUMENT_RETENTION_DAYS)
    expired = Document.objects.filter(
        file_deleted_at__isnull=True,
        order__status__in=PrintOrder.CLOSED_STATUSES,
        order__closed_at__lt=closed_cutoff,
    )
    files_deleted = 0
    for doc in expired.iterator():
        doc.delete_file()
        files_deleted += 1

    draft_cutoff = now - timedelta(hours=settings.ORPHAN_UPLOAD_HOURS)
    drafts_deleted = 0
    for draft in PrintOrder.objects.filter(status=PrintOrder.Status.DRAFT, updated_at__lt=draft_cutoff):
        for doc in draft.documents.all():
            doc.file.delete(save=False)
        draft.delete()
        drafts_deleted += 1
    log.info("Retention: %s files purged, %s abandoned drafts removed", files_deleted, drafts_deleted)
    return files_deleted, drafts_deleted
