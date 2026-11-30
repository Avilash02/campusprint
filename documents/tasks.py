from celery import shared_task

from .retention import purge_expired_documents as _purge


@shared_task
def purge_expired_documents():
    return _purge()
