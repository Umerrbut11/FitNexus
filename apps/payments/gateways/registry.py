from apps.memberships.models import PaymentMethod

from apps.payments.gateways.base import GatewayError
from apps.payments.gateways.manual import ManualGateway
from apps.payments.gateways.stripe import StripeGateway
from apps.payments.gateways.unavailable import UnavailableGateway


_GATEWAYS = {
    PaymentMethod.MethodType.CASH: ManualGateway,
    PaymentMethod.MethodType.BANK_TRANSFER: ManualGateway,
    PaymentMethod.MethodType.STRIPE: StripeGateway,
    PaymentMethod.MethodType.JAZZCASH: lambda: UnavailableGateway("jazzcash"),
    PaymentMethod.MethodType.EASYPAISA: lambda: UnavailableGateway("easypaisa"),
}


def get_gateway(method_type: str):
    """Return the gateway implementation for a PaymentMethod type."""
    try:
        gateway_factory = _GATEWAYS[method_type]
    except KeyError as exc:
        raise GatewayError(
            f"Unsupported payment method: {method_type}"
        ) from exc

    return gateway_factory()
