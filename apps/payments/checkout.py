"""
Online checkout (JazzCash / Easypaisa): start an attempt and apply a verified result.

Rules that keep this safe:
  * The amount, the Payment and the gym are fixed in a GatewayCheckout row
    BEFORE the customer leaves FitNexus. A callback only says "reference X was
    paid"; it can never choose the payment or the amount.
  * A result is applied only if the gateway's reported amount equals the amount
    we asked for (a tampered or partial amount is rejected).
  * Applying a result is idempotent and race-safe: the checkout row is locked,
    and a checkout that is already PAID or FAILED is never changed again, so a
    repeated callback cannot credit the same money twice.
  * The money is recorded through services.record_transaction(), the single
    place that updates Payment.status.
"""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal

from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.memberships.models import GatewayCheckout, Membership, Payment, PaymentMethod, Transaction
from apps.payments.gateways.base import GatewayError, GatewayVerificationError
from apps.payments.services import record_transaction

logger = logging.getLogger(__name__)

ONLINE_METHODS = {
    PaymentMethod.MethodType.JAZZCASH: GatewayCheckout.Provider.JAZZCASH,
    PaymentMethod.MethodType.EASYPAISA: GatewayCheckout.Provider.EASYPAISA,
}
FINAL_STATUSES = {GatewayCheckout.Status.PAID, GatewayCheckout.Status.FAILED}


class CheckoutError(GatewayError):
    """The checkout cannot be started (nothing to pay, wrong currency, ...)."""


def outstanding_amount(payment: Payment) -> Decimal:
    totals = payment.transactions.filter(status=Transaction.Status.COMPLETED).aggregate(
        charged=Sum("amount", filter=Q(transaction_type=Transaction.TransactionType.CHARGE)),
        refunded=Sum("amount", filter=Q(transaction_type=Transaction.TransactionType.REFUND)),
    )
    net_paid = (totals["charged"] or Decimal("0")) - (totals["refunded"] or Decimal("0"))
    return max(payment.amount_due - net_paid, Decimal("0"))


def new_reference(provider: str) -> str:
    """20-character alphanumeric order reference, unique (JazzCash/Easypaisa limit is 20)."""
    prefix = "T" if provider == GatewayCheckout.Provider.JAZZCASH else "E"
    return prefix + uuid.uuid4().hex[:19].upper()


def start_checkout(*, payment: Payment, payment_method: PaymentMethod, user) -> GatewayCheckout:
    """Create the attempt that fixes amount, payment and gym before redirecting."""
    provider = ONLINE_METHODS.get(payment_method.method_type)
    if provider is None:
        raise CheckoutError("This payment method does not support online checkout.")
    if payment_method.gym_id != payment.gym_id or not payment_method.is_active:
        raise CheckoutError("This payment method is not available for this payment.")
    if payment.currency != "PKR":
        raise CheckoutError("JazzCash and Easypaisa accept PKR payments only.")
    amount = outstanding_amount(payment)
    if amount <= 0:
        raise CheckoutError("This payment has nothing left to pay.")
    return GatewayCheckout.objects.create(
        gym=payment.gym,
        payment=payment,
        payment_method=payment_method,
        initiated_by=user,
        provider=provider,
        reference=new_reference(provider),
        amount=amount,
        currency=payment.currency,
    )


def _activate_membership_if_pending(membership: Membership | None) -> None:
    """A PENDING membership becomes ACTIVE once its payment is fully paid."""
    if membership is None or membership.status != Membership.Status.PENDING:
        return
    membership.status = Membership.Status.ACTIVE
    membership.save(update_fields=["status", "updated_at"])
    logger.info("Membership %s activated after a verified online payment.", membership.id)


def apply_result(result, *, provider: str) -> GatewayCheckout:
    """
    Apply a VERIFIED gateway result to its checkout. Returns the checkout.
    Raises GatewayVerificationError for an unknown reference. A "paid" result
    whose amount differs from the checkout fails the checkout and credits nothing.
    """
    with db_transaction.atomic():
        checkout = (
            GatewayCheckout.objects.select_for_update()
            .select_related("payment", "payment__membership", "payment_method")
            .filter(reference=result.reference, provider=provider)
            .first()
        )
        if checkout is None:
            raise GatewayVerificationError("Unknown checkout reference.")
        if checkout.status in FINAL_STATUSES:
            return checkout  # repeated callback: nothing changes

        checkout.gateway_code = result.code[:20]
        checkout.gateway_message = result.message[:255]
        checkout.gateway_reference = result.gateway_reference[:100]
        checkout.raw_response = result.raw

        if result.outcome == "paid":
            if result.amount is None or Decimal(result.amount) != checkout.amount:
                checkout.status = GatewayCheckout.Status.FAILED
                checkout.gateway_message = "Amount reported by the gateway does not match the checkout."
                checkout.completed_at = timezone.now()
                checkout.save()
                logger.warning(
                    "Gateway amount mismatch for %s: expected %s, got %s",
                    checkout.reference, checkout.amount, result.amount,
                )
                return checkout
            txn = record_transaction(
                gym=checkout.gym,
                payment=checkout.payment,
                payment_method=checkout.payment_method,
                transaction_type=Transaction.TransactionType.CHARGE,
                amount=checkout.amount,
                currency=checkout.currency,
                reference_number=checkout.reference,
                notes=f"{checkout.get_provider_display()} online payment"
                + (f" (gateway ref {checkout.gateway_reference})" if checkout.gateway_reference else ""),
                status=Transaction.Status.COMPLETED,
            )
            checkout.transaction = txn
            checkout.status = GatewayCheckout.Status.PAID
            checkout.completed_at = timezone.now()
            checkout.save()
            checkout.payment.refresh_from_db()
            if checkout.payment.status == Payment.Status.PAID:
                _activate_membership_if_pending(checkout.payment.membership)
        elif result.outcome == "pending":
            checkout.status = GatewayCheckout.Status.PENDING
            checkout.save()
        else:
            checkout.status = GatewayCheckout.Status.FAILED
            checkout.completed_at = timezone.now()
            checkout.save()
    return checkout


def mark_awaiting_verification(reference: str, *, provider: str, raw: dict) -> GatewayCheckout | None:
    """The customer came back but we could not verify yet (e.g. Easypaisa inquiry unavailable)."""
    with db_transaction.atomic():
        checkout = (
            GatewayCheckout.objects.select_for_update()
            .filter(reference=reference, provider=provider)
            .first()
        )
        if checkout is None or checkout.status in FINAL_STATUSES:
            return checkout
        checkout.status = GatewayCheckout.Status.AWAITING_VERIFICATION
        checkout.raw_response = raw
        checkout.save(update_fields=["status", "raw_response", "updated_at"])
        return checkout
