from abc import ABC, abstractmethod


class GatewayError(Exception):
    """Base exception for payment gateway errors."""


# Backward-compatible alias for gateway modules using the older name.
PaymentGatewayError = GatewayError


class GatewayUnavailableError(GatewayError):
    """Raised when a payment provider is not currently available."""


class PaymentGateway(ABC):
    """Common contract for FitNexus payment gateways."""

    provider: str

    @abstractmethod
    def create_checkout(
        self,
        *,
        payment,
        payment_method,
        success_url=None,
        cancel_url=None,
    ):
        """Start an external checkout/payment flow."""

    def verify_webhook(self, *, payload: bytes, signature_header: str):
        raise GatewayError(
            f"{self.provider} does not support webhook verification."
        )

    def process_webhook(self, event):
        raise GatewayError(
            f"{self.provider} does not support webhook processing."
        )

    def record_transaction(
        self,
        *,
        gym,
        payment,
        payment_method,
        transaction_type,
        amount,
        currency=None,
        reference_number="",
        notes="",
        status=None,
    ):
        raise GatewayError(
            f"{self.provider} does not support direct transaction recording."
        )
