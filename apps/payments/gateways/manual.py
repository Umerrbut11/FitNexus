"""Adapter for FitNexus manual payment methods."""

from apps.memberships.models import Payment, PaymentMethod, Transaction
from apps.payments.services import record_transaction

from .base import GatewayError, PaymentGateway


class ManualGateway(PaymentGateway):
    """Manual gateway backed by the existing transaction service."""

    provider = "manual"

    def create_checkout(
        self,
        *,
        payment,
        payment_method,
        success_url=None,
        cancel_url=None,
    ):
        """Manual methods do not provide an external checkout flow."""
        raise GatewayError(
            "Manual payment methods do not support external checkout."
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
        """Record a manual transaction through the existing source-of-truth service."""
        return record_transaction(
            gym=gym,
            payment=payment,
            payment_method=payment_method,
            transaction_type=transaction_type,
            amount=amount,
            currency=currency,
            reference_number=reference_number,
            notes=notes,
            status=status or Transaction.Status.COMPLETED,
        )

    def record_charge(
        self,
        payment: Payment,
        *,
        amount,
        reference_number: str = "",
        notes: str = "",
        status: str = Transaction.Status.COMPLETED,
    ) -> Transaction:
        """Record a manual charge through the existing source-of-truth service."""
        return record_transaction(
            gym=payment.gym,
            payment=payment,
            payment_method=self.payment_method,
            transaction_type=Transaction.TransactionType.CHARGE,
            amount=amount,
            currency=payment.currency,
            reference_number=reference_number,
            notes=notes,
            status=status,
        )
