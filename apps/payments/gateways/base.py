"""Common contract for FitNexus payment gateways."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class GatewayError(Exception):
    """Base exception for payment gateway errors."""


# Backward-compatible alias for gateway modules using the older name.
PaymentGatewayError = GatewayError


class GatewayUnavailableError(GatewayError):
    """Raised when a payment provider is not configured or not available."""


class GatewayVerificationError(GatewayError):
    """Raised when a gateway result cannot be trusted (bad signature, mismatch)."""


@dataclass(frozen=True)
class CheckoutRedirect:
    """
    What the browser must do to start a hosted checkout: submit `fields`
    with `method` to `action_url` (an auto-submitting HTML form).
    """

    action_url: str
    fields: dict = field(default_factory=dict)
    method: str = "POST"


@dataclass(frozen=True)
class GatewayResult:
    """A gateway's answer about one checkout, after our own checks."""

    reference: str
    outcome: str  # "paid" | "pending" | "failed"
    amount: object = None  # Decimal in PKR, as reported by the gateway
    code: str = ""
    message: str = ""
    gateway_reference: str = ""
    raw: dict = field(default_factory=dict)


class PaymentGateway(ABC):
    """Common contract for FitNexus payment gateways."""

    provider: str

    @abstractmethod
    def create_checkout(self, *, checkout, return_url, customer=None) -> CheckoutRedirect:
        """Build the signed redirect that sends the customer to the gateway."""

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
        raise GatewayError(f"{self.provider} does not support direct transaction recording.")
