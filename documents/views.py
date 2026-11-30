import logging

import pymupdf
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse

from .permissions import get_accessible_document

log = logging.getLogger("campusprint.documents")


def _private(response):
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def download(request, pk):
    doc = get_accessible_document(request.user, pk)
    try:
        fh = doc.file.open("rb")
    except FileNotFoundError:
        log.error("File missing for document %s", doc.pk)
        raise Http404
    resp = FileResponse(fh, as_attachment=True, filename=doc.original_name, content_type=doc.content_type)
    return _private(resp)


@login_required
def preview(request, pk):
    """Inline preview: images as-is, PDFs as a PNG of the requested page."""
    doc = get_accessible_document(request.user, pk)
    if doc.kind == "image":
        try:
            return _private(FileResponse(doc.file.open("rb"), content_type=doc.content_type))
        except FileNotFoundError:
            raise Http404
    try:
        page_no = max(1, min(int(request.GET.get("page", 1)), doc.page_count))
    except ValueError:
        page_no = 1
    try:
        with doc.file.open("rb") as fh, pymupdf.open(stream=fh.read(), filetype="pdf") as pdf:
            page = pdf[page_no - 1]
            zoom = min(2.0, 900 / max(page.rect.width, 1))
            png = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
    except FileNotFoundError:
        raise Http404
    except Exception:
        log.exception("Preview failed for document %s", doc.pk)
        raise Http404
    return _private(HttpResponse(png, content_type="image/png"))
