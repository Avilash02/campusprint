import logging

from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .gateways import get_gateway
from .services import PaymentError, apply_gateway_result

log = logging.getLogger("campusprint.payments")


@csrf_exempt  # gateways post server-to-server; authenticity is checked by verify_callback
@require_POST
def gateway_webhook(request):
    gateway = get_gateway()
    if gateway is None:
        raise Http404
    try:
        result = gateway.verify_callback(request)
        apply_gateway_result(result, gateway.name)
    except PaymentError as e:
        log.warning("Rejected payment callback: %s", e)
        return HttpResponseBadRequest("rejected")
    return HttpResponse("ok")
