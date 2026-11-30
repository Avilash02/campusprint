"""Create demonstration data for development. Never run in production."""
import secrets

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import ShopkeeperProfile, StudentProfile, User
from pricing.models import ShopPricing
from shops.models import Shop

SHOPS = [
    dict(name="Library Xerox Point", location="Central Library, ground floor",
         description="Fast B&W printing, spiral binding while you wait.", contact_phone="+91 98000 00001"),
    dict(name="Main Gate Print Hub", location="Next to the main gate canteen",
         description="Colour prints, A3 posters and project binding.", contact_phone="+91 98000 00002"),
]


class Command(BaseCommand):
    help = "Seed demo accounts and shops (development only). Password from DEMO_PASSWORD or random."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Allow running when DEBUG is off.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("Refusing to seed demo data with DEBUG off. Use --force if you are sure.")
        import os
        from datetime import time

        password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(9)

        def user(email, role, first, last=""):
            u, created = User.objects.get_or_create(email=email, defaults=dict(role=role, first_name=first, last_name=last))
            if created:
                u.set_password(password)
                if role == User.Role.ADMIN:
                    u.is_staff = u.is_superuser = True
                u.save()
            return u

        user("admin@campusprint.test", User.Role.ADMIN, "Campus", "Admin")
        shops = []
        for i, data in enumerate(SHOPS, start=1):
            shop, _ = Shop.objects.get_or_create(name=data["name"], defaults={
                **data, "opening_time": time(8, 30), "closing_time": time(18, 0)})
            ShopPricing.objects.get_or_create(shop=shop, defaults=dict(bw_double_side=1.50) if i == 1 else {})
            keeper = user(f"shop{i}@campusprint.test", User.Role.SHOPKEEPER, f"Shopkeeper {i}")
            ShopkeeperProfile.objects.get_or_create(user=keeper, defaults={"shop": shop})
            shops.append(shop)
        student = user("student@campusprint.test", User.Role.STUDENT, "Asha", "Verma")
        StudentProfile.objects.get_or_create(user=student, defaults={"usn": "NN25MCA020", "department": "MCA"})

        self.stdout.write(self.style.SUCCESS("Demo data ready. Accounts (new ones use this password):"))
        for e in ["admin@campusprint.test", "shop1@campusprint.test", "shop2@campusprint.test", "student@campusprint.test"]:
            self.stdout.write(f"  {e}")
        self.stdout.write(f"  password: {password}")
