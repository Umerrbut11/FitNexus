"""Adapter for staff-recorded payments (cash, bank transfer, wallet transfer)."""

from apps.memberships.models import Transaction
from apps.payments.services import record_transaction

from .base import GatewayError, PaymentGateway


class ManualGateway(PaymentGateway):
    """
    Staff record a payment they received themselves (cash at the desk, a bank
    slip, or money sent to the gym's own JazzCash / Easypaisa account).
    """

    provider = "manual"

    def create_checkout(self, *, checkout, return_url, customer=None):
        raise GatewayError("Manual payment methods do not support online checkout.")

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
        """Record a manual transaction through the single source-of-truth service."""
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
