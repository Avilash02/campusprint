from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from documents.retention import purge_expired_documents
from documents.validation import validate_upload
from orders import services
from orders.models import PrintOrder
from orders.tests.factories import (MediaTestCase, make_pdf_bytes, make_shop, make_shopkeeper, make_student,
                                    pdf_upload, png_upload)


class ValidationTests(MediaTestCase):
    def test_valid_pdf_page_count(self):
        self.assertEqual(validate_upload(pdf_upload(pages=7)).page_count, 7)

    def test_renamed_text_file_rejected(self):
        with self.assertRaisesMessage(ValidationError, "not a valid PDF"):
            validate_upload(SimpleUploadedFile("x.pdf", b"hello"))

    def test_empty_file_rejected(self):
        with self.assertRaisesMessage(ValidationError, "empty"):
            validate_upload(SimpleUploadedFile("x.pdf", b""))

    def test_unsupported_extension(self):
        with self.assertRaisesMessage(ValidationError, "not supported"):
            validate_upload(SimpleUploadedFile("x.docx", b"PK\x03\x04"))

    def test_extension_must_match_content(self):
        with self.assertRaisesMessage(ValidationError, "does not match"):
            validate_upload(png_upload("photo.jpg"))

    def test_password_protected_pdf_rejected(self):
        f = SimpleUploadedFile("locked.pdf", make_pdf_bytes(2, password="secret"))
        with self.assertRaisesMessage(ValidationError, "password-protected"):
            validate_upload(f)

    @override_settings(MAX_UPLOAD_MB=0)
    def test_size_limit(self):
        with self.assertRaisesMessage(ValidationError, "larger than"):
            validate_upload(pdf_upload())


class RetentionTests(MediaTestCase):
    def test_closed_order_files_purged_after_retention(self):
        shop = make_shop()
        keeper = make_shopkeeper(shop)
        student = make_student()
        draft = services.get_or_create_draft(student, shop=shop)
        doc = services.add_document(draft, pdf_upload())
        path = Path(doc.file.path)
        order = services.submit_order(draft.pk, student)
        services.reject_order(order.pk, keeper, "Closed today")
        self.assertEqual(purge_expired_documents(), (0, 0))  # still within retention
        files, _ = purge_expired_documents(now=timezone.now() + timedelta(days=30))
        self.assertEqual(files, 1)
        doc.refresh_from_db()
        self.assertIsNotNone(doc.file_deleted_at)
        self.assertFalse(path.exists())

    def test_abandoned_drafts_removed(self):
        student = make_student()
        draft = services.get_or_create_draft(student)
        doc = services.add_document(draft, pdf_upload())
        path = Path(doc.file.path)
        _, drafts = purge_expired_documents(now=timezone.now() + timedelta(days=2))
        self.assertEqual(drafts, 1)
        self.assertFalse(PrintOrder.objects.exists())
        self.assertFalse(path.exists())
