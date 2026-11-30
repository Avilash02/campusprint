from django.test import TestCase
from django.urls import reverse

from orders.tests.factories import make_shop


class PublicPageTests(TestCase):
    def test_landing_lists_open_shops(self):
        make_shop("Library Xerox")
        r = self.client.get(reverse("dashboard:landing"))
        self.assertContains(r, "Library Xerox")

    def test_friendly_404_page(self):
        r = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "Page not found", status_code=404)
