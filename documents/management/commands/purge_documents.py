from django.core.management.base import BaseCommand

from documents.retention import purge_expired_documents


class Command(BaseCommand):
    help = "Apply the document retention policy (also runs hourly via Celery beat)."

    def handle(self, *args, **opts):
        files, drafts = purge_expired_documents()
        self.stdout.write(self.style.SUCCESS(f"Purged {files} file(s), removed {drafts} abandoned draft(s)."))
