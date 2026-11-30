import re

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from accounts.models import StudentProfile, User
from orders.tests.factories import PASSWORD, make_admin, make_shop, make_shopkeeper, make_student


class RegistrationTests(TestCase):
    def register(self, usn, email="ravi@example.com"):
        return self.client.post(reverse("accounts:register"), {
            "first_name": "Ravi", "email": email, "usn": usn, "password": PASSWORD,
        })

    def test_register_creates_student_with_usn(self):
        r = self.register(" nn25mca020 ", email="Ravi@Example.com")
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)
        u = User.objects.get(email="ravi@example.com")
        self.assertEqual(u.role, User.Role.STUDENT)
        self.assertEqual(StudentProfile.objects.get(user=u).usn, "NN25MCA020")
        self.assertEqual(u.usn, "NN25MCA020")

    def test_usn_format_checked(self):
        for ok in ["NN26BA090", "NN25MCA020", "AB24CSEA123"]:
            self.assertTrue(re.fullmatch(settings.USN_PATTERN, ok), ok)
        for bad in ["CS101", "NN25MCA20", "1234567890", "NN2XMCA020"]:
            self.assertContains(self.register(bad), "Enter a valid USN", msg_prefix=bad)

    def test_duplicate_usn_rejected(self):
        make_student(usn="NN25MCA020")
        self.assertContains(self.register("nn25mca020"), "already exists")

    def test_login_with_usn(self):
        make_student(usn="NN25MCA020")
        r = self.client.post(reverse("accounts:login"), {"email": "nn25mca020", "password": PASSWORD})
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"email": "NN25MCA999", "password": PASSWORD})
        self.assertContains(r, "Incorrect email/USN or password")

    def test_login_with_email_and_safe_next(self):
        make_student()
        r = self.client.post(reverse("accounts:login"), {
            "email": "student@test.local", "password": PASSWORD, "next": "https://evil.example/"
        })
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)


class RoleAccessTests(TestCase):
    def setUp(self):
        self.shop = make_shop()
        self.student = make_student()
        self.keeper = make_shopkeeper(self.shop)
        self.admin = make_admin()

    def test_student_blocked_from_shop_and_admin_portals(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("shopkeeper:dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:admin_home")).status_code, 403)

    def test_shopkeeper_blocked_from_admin_and_student_wizard(self):
        self.client.force_login(self.keeper)
        self.assertEqual(self.client.get(reverse("dashboard:admin_home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("orders:new")).status_code, 403)

    def test_home_routes_by_role(self):
        for user, target in [(self.admin, "dashboard:admin_home"), (self.keeper, "shopkeeper:dashboard")]:
            self.client.force_login(user)
            self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse(target))
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("dashboard:home")), "New print order")

    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse("orders:new"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("accounts:login"), r["Location"])

    def test_admin_pages_render(self):
        self.client.force_login(self.admin)
        for name in ["admin_home", "admin_shops", "admin_shop_new", "admin_shopkeeper_new",
                     "admin_students", "admin_orders", "admin_complaints", "admin_central_qr"]:
            self.assertEqual(self.client.get(reverse(f"dashboard:{name}")).status_code, 200, name)

    def test_deactivated_user_cannot_log_in(self):
        self.student.is_active = False
        self.student.save()
        r = self.client.post(reverse("accounts:login"), {"email": self.student.email, "password": PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
