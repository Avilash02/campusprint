from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Document


def can_access_document(user, doc: Document) -> bool:
    """Students: only their own files. Shopkeepers: only submitted orders of their own shop.
    Administrators manage metadata but cannot open student files."""
    if not user.is_authenticated or not doc.is_available:
        return False
    if user.is_student:
        return doc.owner_id == user.pk
    if user.is_shopkeeper:
        shop = user.shop
        return shop is not None and doc.order.shop_id == shop.pk and doc.order.status != "draft"
    return False


def get_accessible_document(user, pk) -> Document:
    doc = get_object_or_404(Document.objects.select_related("order"), pk=pk)
    if not can_access_document(user, doc):
        raise Http404  # do not reveal that the document exists
    return doc
