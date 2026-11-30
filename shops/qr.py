"""QR code generation for the central campus code and per-shop codes."""
import io

import qrcode
from django.conf import settings
from django.urls import reverse
from qrcode.constants import ERROR_CORRECT_M


def central_url():
    return settings.SITE_URL + reverse("dashboard:landing")


def shop_url(shop):
    return settings.SITE_URL + reverse("dashboard:shop_qr", args=[shop.qr_token])


def qr_png(data: str, box_size: int = 12) -> bytes:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=box_size, border=3)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1E293B", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
