"""Which gateway handles which PaymentMethod type."""

from apps.memberships.models import PaymentMethod
from apps.payments.gateways.base import GatewayError
from apps.payments.gateways.easypaisa import EasypaisaGateway
from apps.payments.gateways.jazzcash import JazzCashGateway
from apps.payments.gateways.manual import ManualGateway

# Staff can always record a payment received by hand (manual), including money
# sent to the gym's own JazzCash / Easypaisa wallet.
_MANUAL = {
    PaymentMethod.MethodType.CASH,
    PaymentMethod.MethodType.BANK_TRANSFER,
    PaymentMethod.MethodType.JAZZCASH,
    PaymentMethod.MethodType.EASYPAISA,
}

# Online hosted checkout (customer pays on the gateway's own page).
_ONLINE = {
    PaymentMethod.MethodType.JAZZCASH: JazzCashGateway,
    PaymentMethod.MethodType.EASYPAISA: EasypaisaGateway,
}


def get_gateway(method_type: str):
    """Gateway used when staff record a payment for this method type."""
    if method_type in _MANUAL:
        return ManualGateway()
    raise GatewayError(f"Unsupported payment method: {method_type}")


def get_online_gateway(method_type: str):
    """Gateway used for online checkout; raises if the type has none."""
    try:
        return _ONLINE[method_type]()
    except KeyError as exc:
        raise GatewayError(f"{method_type} does not support online checkout.") from exc
