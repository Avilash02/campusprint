"""Online payment gateway abstraction.

No gateway ships enabled. To add one (Razorpay, Stripe, PayU, ...):

1. Subclass BaseGateway and implement `create_checkout` and `verify_callback`.
2. `verify_callback` MUST check the gateway's signature / call the gateway's
   API server-side. Never trust amounts or statuses sent by the browser.
3. Set PAYMENT_GATEWAY=path.to.YourGateway in the environment.

Until then the online payment option is hidden from students.
"""
from dataclasses import dataclass

from django.conf import settings
from django.utils.module_loading import import_string


@dataclass
class Checkout:
    redirect_url: str
    reference: str


@dataclass
class VerificationResult:
    verified: bool
    reference: str
    amount: object = None  # Decimal confirmed by the gateway
    raw: dict = None


class BaseGateway:
    name = "base"

    def create_checkout(self, payment, return_url) -> Checkout:  # pragma: no cover - interface
        raise NotImplementedError

    def verify_callback(self, request) -> VerificationResult:  # pragma: no cover - interface
        raise NotImplementedError


def get_gateway():
    path = settings.PAYMENT_GATEWAY
    if not path:
        return None
    return import_string(path)()


def online_payments_enabled():
    return bool(settings.PAYMENT_GATEWAY)
