"""Provider adapters deliberately deferred to later implementation steps."""

from .base import GatewayError, PaymentGateway


class UnavailableGateway(PaymentGateway):
    """Recognized provider whose external integration is not implemented yet."""

    def __init__(self, provider):
        self.provider = provider

    def create_checkout(
        self,
        *,
        payment,
        payment_method,
        success_url=None,
        cancel_url=None,
    ):
        raise GatewayError(
            f"The {self.provider} gateway is not implemented yet."
        )
