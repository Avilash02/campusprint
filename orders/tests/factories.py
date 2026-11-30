"""Shared test helpers."""
import io
import shutil
import tempfile

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from accounts.models import ShopkeeperProfile, StudentProfile, User
from pricing.models import ShopPricing
from shops.models import Shop

PASSWORD = "Str0ng-test-pass!"


def make_pdf_bytes(pages=3, password=None):
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page().insert_text((72, 72), f"Page {i + 1}")
    kwargs = {}
    if password:
        kwargs = dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    data = doc.tobytes(**kwargs)
    doc.close()
    return data


def pdf_upload(name="report.pdf", pages=3, **kw):
    return SimpleUploadedFile(name, make_pdf_bytes(pages, **kw), content_type="application/pdf")


def png_upload(name="photo.png", fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (20, 30), "white").save(buf, format=fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def make_student(email="student@test.local", usn="NN25MCA001"):
    u = User.objects.create_user(email=email, password=PASSWORD, first_name="Stu", role=User.Role.STUDENT)
    StudentProfile.objects.create(user=u, usn=usn)
    return u


def make_shop(name="Shop A", **pricing):
    shop = Shop.objects.create(name=name, location="Campus")
    ShopPricing.objects.create(shop=shop, **pricing)
    return shop


def make_shopkeeper(shop, email="keeper@test.local"):
    u = User.objects.create_user(email=email, password=PASSWORD, first_name="Keep", role=User.Role.SHOPKEEPER)
    ShopkeeperProfile.objects.create(user=u, shop=shop)
    return u


def make_admin(email="admin@test.local"):
    return User.objects.create_user(email=email, password=PASSWORD, first_name="Ad", role=User.Role.ADMIN)


class MediaTestCase(TestCase):
    """Stores uploaded files in a throwaway directory."""

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(PRIVATE_MEDIA_ROOT=cls._media, MAX_UPLOAD_MB=5)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
