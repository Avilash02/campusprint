"""Upload validation: extension, size AND actual file content are checked."""
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".jpg": "image", ".jpeg": "image", ".png": "image"}
IMAGE_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
CONTENT_TYPES = {"pdf": "application/pdf", "JPEG": "image/jpeg", "PNG": "image/png"}

Image.MAX_IMAGE_PIXELS = 80_000_000  # guard against decompression bombs


@dataclass
class UploadInfo:
    kind: str
    content_type: str
    page_count: int
    sha256: str


def validate_upload(uploaded_file) -> UploadInfo:
    name = uploaded_file.name or ""
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(f"“{name}” is not supported. Upload a PDF, JPG or PNG file.")

    size = uploaded_file.size or 0
    if size == 0:
        raise ValidationError(f"“{name}” is empty.")
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if size > max_bytes:
        raise ValidationError(f"“{name}” is larger than {settings.MAX_UPLOAD_MB} MB.")

    uploaded_file.seek(0)
    data = uploaded_file.read()
    uploaded_file.seek(0)
    if len(data) != size:
        raise ValidationError(f"“{name}” did not upload completely. Please try again.")
    digest = hashlib.sha256(data).hexdigest()

    if ALLOWED_EXTENSIONS[ext] == "pdf":
        if b"%PDF-" not in data[:1024]:
            raise ValidationError(f"“{name}” is not a valid PDF file.")
        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception:
            raise ValidationError(f"“{name}” could not be read. The PDF may be damaged.")
        try:
            if doc.needs_pass:
                raise ValidationError(f"“{name}” is password-protected. Remove the password and upload again.")
            pages = doc.page_count
        finally:
            doc.close()
        if pages < 1:
            raise ValidationError(f"“{name}” has no pages.")
        if pages > settings.MAX_PDF_PAGES:
            raise ValidationError(f"“{name}” has {pages} pages; the limit is {settings.MAX_PDF_PAGES}.")
        return UploadInfo("pdf", CONTENT_TYPES["pdf"], pages, digest)

    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError(f"“{name}” is not a valid image.")
    if fmt != IMAGE_FORMATS[ext]:
        raise ValidationError(f"“{name}” content does not match its file extension.")
    return UploadInfo("image", CONTENT_TYPES[fmt], 1, digest)
