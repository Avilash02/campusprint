from django.test import TestCase
from django.urls import reverse

from orders.tests.factories import make_admin, make_shop, make_student


class QrTests(TestCase):
    def setUp(self):
        self.shop = make_shop()

    def test_shop_qr_preselects_shop_for_student(self):
        self.client.force_login(make_student())
        r = self.client.get(reverse("dashboard:shop_qr", args=[self.shop.qr_token]))
        self.assertRedirects(r, reverse("orders:new") + f"?shop={self.shop.qr_token}", fetch_redirect_response=False)

    def test_shop_qr_for_anonymous_shows_shop(self):
        r = self.client.get(reverse("dashboard:shop_qr", args=[self.shop.qr_token]))
        self.assertContains(r, self.shop.name)

    def test_unknown_or_deactivated_qr_404(self):
        self.assertEqual(self.client.get(reverse("dashboard:shop_qr", args=["nope"])).status_code, 404)
        self.shop.is_active = False
        self.shop.save()
        self.assertEqual(self.client.get(reverse("dashboard:shop_qr", args=[self.shop.qr_token])).status_code, 404)

    def test_tokens_are_unique_and_regenerable(self):
        other = make_shop("Shop B")
        self.assertNotEqual(self.shop.qr_token, other.qr_token)
        old = self.shop.qr_token
        self.shop.regenerate_qr_token()
        self.assertNotEqual(old, self.shop.qr_token)
        self.assertEqual(self.client.get(reverse("dashboard:shop_qr", args=[old])).status_code, 404)

    def test_admin_downloads_png(self):
        self.client.force_login(make_admin())
        r = self.client.get(reverse("dashboard:admin_shop_qr_png", args=[self.shop.pk]) + "?download=1")
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertTrue(r.content.startswith(b"\x89PNG"))
        self.assertIn("attachment", r["Content-Disposition"])

    def test_no_turnaround_estimate_without_data(self):
        self.assertIsNone(self.shop.approx_turnaround_minutes())
