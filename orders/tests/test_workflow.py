from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from documents.models import Document
from orders import services
from orders.models import OrderStatusHistory, PrintOrder
from orders.tasks import remind_uncollected
from payments.models import Payment

from .factories import (MediaTestCase, PASSWORD, make_admin, make_pdf_bytes, make_shop, make_shopkeeper,
                        make_student, pdf_upload, png_upload)

S = PrintOrder.Status


class Base(MediaTestCase):
    def setUp(self):
        self.shop = make_shop("Shop A", bw_single_side="2", colour_single_side="10")
        self.keeper = make_shopkeeper(self.shop)
        self.student = make_student()

    def draft_with_pdf(self, pages=3, student=None):
        student = student or self.student
        draft = services.get_or_create_draft(student, shop=self.shop)
        doc = services.add_document(draft, pdf_upload(pages=pages))
        return draft, doc

    def submitted(self, **kw):
        draft, doc = self.draft_with_pdf(**kw)
        return services.submit_order(draft.pk, self.student), doc


class ServiceWorkflowTests(Base):
    def test_full_happy_path_is_three_clicks_for_the_shop(self):
        order, _ = self.submitted(pages=3)
        self.assertEqual(order.status, S.SUBMITTED)
        self.assertEqual(order.final_total, Decimal("6.00"))  # the price shown is the price
        self.assertRegex(order.order_number, r"^CP\d{6}-[A-Z0-9]{4}$")
        self.assertTrue(self.keeper.notifications.filter(kind="new_order").exists())

        services.start_printing(order.pk, self.keeper)
        services.mark_ready(order.pk, self.keeper)
        services.mark_collected(order.pk, self.keeper)

        order.refresh_from_db()
        self.assertEqual(order.status, S.COMPLETED)
        self.assertEqual(order.payment.status, Payment.Status.PAID)
        self.assertEqual(order.payment.amount, Decimal("6.00"))
        self.assertEqual(list(order.history.values_list("to_status", flat=True)),
                         [S.SUBMITTED, S.PRINTING, S.READY, S.COMPLETED])
        kinds = set(self.student.notifications.values_list("kind", flat=True))
        self.assertTrue({"printing", "ready"} <= kinds)

    def test_double_submission_is_rejected(self):
        draft, _ = self.draft_with_pdf()
        services.submit_order(draft.pk, self.student)
        with self.assertRaisesMessage(services.OrderActionError, "already submitted"):
            services.submit_order(draft.pk, self.student)
        self.assertEqual(OrderStatusHistory.objects.filter(to_status=S.SUBMITTED).count(), 1)

    def test_steps_cannot_be_skipped_or_repeated(self):
        order, _ = self.submitted()
        with self.assertRaises(services.OrderActionError):
            services.mark_ready(order.pk, self.keeper)
        with self.assertRaises(services.OrderActionError):
            services.mark_collected(order.pk, self.keeper)
        services.start_printing(order.pk, self.keeper)
        with self.assertRaises(services.OrderActionError):
            services.start_printing(order.pk, self.keeper)  # e.g. double click

    def test_other_shopkeeper_cannot_act(self):
        other_keeper = make_shopkeeper(make_shop("Shop B"), "other@test.local")
        order, _ = self.submitted()
        with self.assertRaises(services.OrderActionError):
            services.start_printing(order.pk, other_keeper)

    def test_student_can_cancel_only_while_new(self):
        order, _ = self.submitted()
        services.cancel_by_student(order.pk, self.student)
        order.refresh_from_db()
        self.assertEqual(order.status, S.CANCELLED)
        self.assertEqual(order.payment.status, Payment.Status.VOID)
        self.assertTrue(self.keeper.notifications.filter(kind="cancelled").exists())

        order2, _ = self.submitted()
        services.start_printing(order2.pk, self.keeper)
        with self.assertRaisesMessage(services.OrderActionError, "can’t be cancelled"):
            services.cancel_by_student(order2.pk, self.student)

    def test_price_change_needs_reason_and_is_charged(self):
        order, _ = self.submitted()
        with self.assertRaisesMessage(services.OrderActionError, "why"):
            services.change_price(order.pk, self.keeper, "9.00", "")
        services.change_price(order.pk, self.keeper, "9.00", "Added cover page")
        self.assertTrue(self.student.notifications.filter(kind="price").exists())
        services.start_printing(order.pk, self.keeper)
        services.mark_ready(order.pk, self.keeper)
        services.mark_collected(order.pk, self.keeper)
        order.refresh_from_db()
        self.assertEqual(order.payment.amount, Decimal("9.00"))
        self.assertEqual(order.estimated_total, Decimal("6.00"))

    def test_reject_requires_reason_and_notifies(self):
        order, _ = self.submitted()
        with self.assertRaises(services.OrderActionError):
            services.reject_order(order.pk, self.keeper, "")
        services.reject_order(order.pk, self.keeper, "File is blank")
        self.assertTrue(self.student.notifications.filter(kind="rejected").exists())

    def test_unavailable_shop_blocks_submission(self):
        draft, _ = self.draft_with_pdf()
        self.shop.is_accepting_orders = False
        self.shop.save()
        with self.assertRaisesMessage(services.OrderActionError, "not taking orders"):
            services.submit_order(draft.pk, self.student)

    def test_duplicate_file_in_same_order_rejected(self):
        data = make_pdf_bytes(2)
        draft = services.get_or_create_draft(self.student, shop=self.shop)
        services.add_document(draft, SimpleUploadedFile("a.pdf", data))
        with self.assertRaisesMessage(Exception, "already in this order"):
            services.add_document(draft, SimpleUploadedFile("copy.pdf", data))

    def test_image_counts_as_one_page(self):
        draft = services.get_or_create_draft(self.student, shop=self.shop)
        self.assertEqual(services.add_document(draft, png_upload()).page_count, 1)

    def test_uncollected_reminder_sent_once(self):
        order, _ = self.submitted()
        services.start_printing(order.pk, self.keeper)
        services.mark_ready(order.pk, self.keeper)
        later = timezone.now() + timedelta(days=5)
        self.assertEqual(remind_uncollected(now=later), 1)
        self.assertEqual(remind_uncollected(now=later), 0)


class StudentPageTests(Base):
    def order_data(self, doc, **extra):
        data = {"copies": 2, "colour_mode": "custom", f"colour_{doc.pk}": "1", "double_sided": "False",
                "paper_size": "A4", f"range_{doc.pk}": "", "binding": "staple", "shop": self.shop.pk}
        data.update(extra)
        return data

    def test_one_page_order(self):
        self.client.login(email=self.student.email, password=PASSWORD)
        r = self.client.get(reverse("orders:new") + f"?shop={self.shop.qr_token}")
        self.assertEqual(r.status_code, 200)
        self.client.post(reverse("orders:upload"), {"files": [pdf_upload(pages=45)]})
        doc = Document.objects.get()

        # Live prices: (1 colour x 10 + 44 bw x 2) x 2 copies + stapling 2 x 2 = 200
        r = self.client.post(reverse("orders:prices"), self.order_data(doc))
        self.assertEqual(r.json()["prices"][str(self.shop.pk)], "200.00")
        r = self.client.post(reverse("orders:prices"), self.order_data(doc, **{f"colour_{doc.pk}": "50"}))
        self.assertIn("only has 45 pages", r.json()["errors"][str(doc.pk)])

        r = self.client.post(reverse("orders:new"), self.order_data(doc, **{f"colour_{doc.pk}": "50"}))
        self.assertContains(r, "only has 45 pages")
        self.assertFalse(PrintOrder.objects.filter(status=S.SUBMITTED).exists())

        r = self.client.post(reverse("orders:new"), self.order_data(doc))
        order = PrintOrder.objects.get(status=S.SUBMITTED)
        self.assertRedirects(r, reverse("orders:detail", args=[order.order_number]))
        self.assertEqual(order.final_total, Decimal("200.00"))
        self.assertEqual([(i.start_page, i.end_page, i.is_colour) for i in doc.settings.page_instructions.all()],
                         [(1, 1, True), (2, 45, False)])

    def test_submit_needs_a_shop(self):
        self.client.login(email=self.student.email, password=PASSWORD)
        self.client.post(reverse("orders:upload"), {"files": [pdf_upload()]})
        doc = Document.objects.get()
        r = self.client.post(reverse("orders:new"), self.order_data(doc, shop=""))
        self.assertContains(r, "Choose a print shop")

    def test_invalid_upload_shows_error(self):
        self.client.login(email=self.student.email, password=PASSWORD)
        fake = SimpleUploadedFile("notes.pdf", b"this is not a pdf", content_type="application/pdf")
        r = self.client.post(reverse("orders:upload"), {"files": [fake]}, follow=True)
        self.assertContains(r, "not a valid PDF")
        self.assertFalse(Document.objects.exists())

    def test_remove_document_before_submission_only(self):
        draft, doc = self.draft_with_pdf()
        self.client.login(email=self.student.email, password=PASSWORD)
        self.client.post(reverse("orders:remove_document", args=[doc.pk]))
        self.assertFalse(Document.objects.filter(pk=doc.pk).exists())
        order, doc2 = self.submitted()
        self.client.post(reverse("orders:remove_document", args=[doc2.pk]))
        self.assertTrue(Document.objects.filter(pk=doc2.pk).exists())


class ShopkeeperPageTests(Base):
    def test_one_click_buttons_from_the_list(self):
        order, doc = self.submitted()
        self.client.login(email=self.keeper.email, password=PASSWORD)
        r = self.client.get(reverse("shopkeeper:dashboard"))
        self.assertContains(r, order.order_number)
        self.assertContains(r, "Start printing")
        self.assertContains(r, reverse("documents:download", args=[doc.pk]))
        back = reverse("shopkeeper:dashboard") + "?tab=new"
        for action, status in [("print", S.PRINTING), ("ready", S.READY), ("collected", S.COMPLETED)]:
            r = self.client.post(reverse("shopkeeper:action", args=[order.order_number, action]), {"back": back})
            self.assertRedirects(r, back, fetch_redirect_response=False)
            order.refresh_from_db()
            self.assertEqual(order.status, status)


class AccessTests(Base):
    def test_students_cannot_see_each_others_orders_or_documents(self):
        order, doc = self.submitted()
        intruder = make_student("intruder@test.local", "NN25MCA002")
        self.client.login(email=intruder.email, password=PASSWORD)
        self.assertEqual(self.client.get(reverse("orders:detail", args=[order.order_number])).status_code, 404)
        self.assertEqual(self.client.get(reverse("documents:download", args=[doc.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("documents:preview", args=[doc.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("orders:cancel", args=[order.order_number])).status_code, 404)
        self.assertEqual(self.client.get(reverse("api:order_status", args=[order.order_number])).status_code, 404)

    def test_shopkeepers_cannot_access_other_shops(self):
        order, doc = self.submitted()
        other = make_shopkeeper(make_shop("Shop B"), "b@test.local")
        self.client.login(email=other.email, password=PASSWORD)
        self.assertEqual(self.client.get(reverse("shopkeeper:order", args=[order.order_number])).status_code, 404)
        self.assertEqual(self.client.get(reverse("documents:download", args=[doc.pk])).status_code, 404)

    def test_owner_and_shop_can_download(self):
        order, doc = self.submitted()
        self.client.login(email=self.keeper.email, password=PASSWORD)
        r = self.client.get(reverse("documents:download", args=[doc.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.client.login(email=self.student.email, password=PASSWORD)
        self.assertEqual(self.client.get(reverse("documents:preview", args=[doc.pk])).status_code, 200)

    def test_shopkeeper_cannot_see_drafts(self):
        _, doc = self.draft_with_pdf()
        self.client.login(email=self.keeper.email, password=PASSWORD)
        self.assertEqual(self.client.get(reverse("documents:download", args=[doc.pk])).status_code, 404)

    def test_admin_cannot_download_student_files(self):
        _, doc = self.submitted()
        self.client.force_login(make_admin())
        self.assertEqual(self.client.get(reverse("documents:download", args=[doc.pk])).status_code, 404)
