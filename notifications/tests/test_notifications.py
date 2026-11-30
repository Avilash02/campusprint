from django.test import TestCase
from django.urls import reverse

from notifications.services import notify
from orders.tests.factories import make_student


class NotificationTests(TestCase):
    def setUp(self):
        self.user = make_student()
        self.client.force_login(self.user)

    def test_unread_badge_and_mark_all_read(self):
        notify(self.user, "Ready to collect", "Order X is ready", link="/dashboard/")
        notify(self.user, "Printing started")
        self.assertEqual(self.client.get(reverse("notifications:unread")).json(), {"unread": 2})
        self.client.post(reverse("notifications:read_all"))
        self.assertEqual(self.client.get(reverse("notifications:unread")).json(), {"unread": 0})

    def test_opening_marks_read_and_follows_link(self):
        n = notify(self.user, "Ready", link="/dashboard/")
        r = self.client.post(reverse("notifications:open", args=[n.pk]))
        self.assertRedirects(r, "/dashboard/", fetch_redirect_response=False)
        n.refresh_from_db()
        self.assertTrue(n.is_read)

    def test_cannot_open_someone_elses_notification(self):
        other = make_student("other@test.local", "NN25MCA009")
        n = notify(other, "Private")
        self.assertEqual(self.client.post(reverse("notifications:open", args=[n.pk])).status_code, 404)
