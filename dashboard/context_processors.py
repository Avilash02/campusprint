from django.conf import settings


def site(request):
    return {"CURRENCY": settings.CURRENCY_SYMBOL, "MAX_UPLOAD_MB": settings.MAX_UPLOAD_MB}
