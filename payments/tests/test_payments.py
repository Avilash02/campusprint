from decimal import Decimal

from django.test import override_settings
from django.urls import reverse

from orders import services
from orders.tests.factories import MediaTestCase, make_shop, make_shopkeeper, make_student, pdf_upload
from payments.gateways import BaseGateway, Checkout, VerificationResult
from payments.models import Payment, PaymentTransaction
from payments.services import PaymentError, apply_gateway_result


class FakeGateway(BaseGateway):
    """Test double: verification result is controlled by the test."""

    name = "fake"
    next_result = None

    def create_checkout(self, payment, return_url):
        return Checkout(redirect_url="https://pay.example/checkout/abc", reference="ref-123")

    def verify_callback(self, request):
        return FakeGateway.next_result


@override_settings(PAYMENT_GATEWAY="payments.tests.test_payments.FakeGateway")
class OnlinePaymentTests(MediaTestCase):
    def setUp(self):
        shop = make_shop()
        self.keeper = make_shopkeeper(shop)
        self.student = make_student()
        draft = services.get_or_create_draft(self.student, shop=shop)
        services.add_document(draft, pdf_upload(pages=2))
        draft.payment_method = "online"
        draft.save()
        self.order = services.submit_order(draft.pk, self.student)
        self.client.force_login(self.student)
        r = self.client.post(reverse("orders:pay_online", args=[self.order.order_number]))
        self.assertEqual(r.status_code, 302)
        self.payment = Payment.objects.get(order=self.order)

    def test_starting_checkout_does_not_mark_paid(self):
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertTrue(self.payment.transactions.filter(kind="online_initiated", reference="ref-123").exists())

    def test_failed_verification_never_marks_paid(self):
        FakeGateway.next_result = VerificationResult(verified=False, reference="ref-123")
        self.client.post(reverse("payments:webhook"))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.FAILED)

    def test_amount_mismatch_rejected(self):
        with self.assertRaises(PaymentError):
            apply_gateway_result(VerificationResult(True, "ref-123", Decimal("1.00")), "fake")
        self.payment.refresh_from_db()
        self.assertNotEqual(self.payment.status, Payment.Status.PAID)

    def test_verified_payment_marks_paid_once(self):
        FakeGateway.next_result = VerificationResult(True, "ref-123", Decimal("4.00"), {"id": "x"})
        self.assertEqual(self.client.post(reverse("payments:webhook")).status_code, 200)
        self.client.post(reverse("payments:webhook"))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PAID)
        self.assertEqual(self.payment.transactions.filter(kind=PaymentTransaction.Kind.ONLINE_VERIFIED).count(), 1)

    def test_unknown_reference_rejected(self):
        FakeGateway.next_result = VerificationResult(True, "forged", Decimal("4.00"))
        self.assertEqual(self.client.post(reverse("payments:webhook")).status_code, 400)


class NoGatewayTests(MediaTestCase):
    def test_webhook_disabled_without_gateway(self):
        self.assertEqual(self.client.post(reverse("payments:webhook")).status_code, 404)

    def test_online_choice_falls_back_to_cash(self):
        shop = make_shop()
        student = make_student()
        draft = services.get_or_create_draft(student, shop=shop)
        services.add_document(draft, pdf_upload())
        draft.payment_method = "online"
        draft.save()
        order = services.submit_order(draft.pk, student)
        self.assertEqual(order.payment.method, "cash")
