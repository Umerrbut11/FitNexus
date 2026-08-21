"""
Stripe integration services for the FitNexus Payments API.

This module extends the existing FitNexus payment architecture.

It does not replace the existing manual payment system. Stripe payments
are recorded through the existing payment service functions so that
Payment.status remains derived from the same source of truth.

Important security rules:
- Client-reported payment status is never trusted.
- Stripe webhook signatures are verified before processing.
- Stripe metadata is used to resolve the existing Payment and
  PaymentMethod records.
- Webhook processing is tenant-scoped through the Payment's gym.
- Duplicate webhook deliveries are ignored safely.
- Membership activation occurs only after a verified successful payment.
"""

import logging

import stripe
from django.conf import settings
from django.db import transaction as db_transaction

from apps.memberships.models import (
    Membership,
    Payment,
    PaymentMethod,
    Transaction,
)
from apps.payments.services import (
    recalculate_payment_status,
    record_transaction,
)


logger = logging.getLogger(__name__)

stripe.api_key = settings.STRIPE_SECRET_KEY


class StripeWebhookError(Exception):
    """
    Raised when a Stripe operation or webhook cannot be safely processed.
    """


def create_checkout_session(
    payment: Payment,
    payment_method: PaymentMethod,
    success_url: str,
    cancel_url: str,
) -> stripe.checkout.Session:
    """
    Create a Stripe Checkout Session for an existing Payment.

    No Transaction is created here because the customer has not
    successfully paid yet.

    The Payment and PaymentMethod IDs are stored in both:
    - Checkout Session metadata
    - PaymentIntent metadata

    PaymentIntent metadata is important because events such as
    payment_intent.payment_failed do not provide client_reference_id.
    """

    if not settings.STRIPE_SECRET_KEY:
        raise StripeWebhookError(
            "Stripe is not configured (STRIPE_SECRET_KEY is empty)."
        )

    if payment_method is None:
        raise StripeWebhookError(
            "A PaymentMethod is required to create a Stripe Checkout Session."
        )

    if payment_method.gym_id != payment.gym_id:
        raise StripeWebhookError(
            "Payment method does not belong to the same gym as this payment."
        )

    if payment.amount_due <= 0:
        raise StripeWebhookError(
            "Payment amount must be greater than zero."
        )

    if payment.status == "paid":
        raise StripeWebhookError(
            "This payment has already been paid."
        )

    amount_minor_units = int(payment.amount_due * 100)

    if amount_minor_units <= 0:
        raise StripeWebhookError(
            "Payment amount is too small for Stripe."
        )

    metadata = {
        "payment_id": str(payment.id),
        "payment_method_id": str(payment_method.id),
        "gym_id": str(payment.gym_id),
    }

    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            client_reference_id=str(payment.id),
            success_url=success_url,
            cancel_url=cancel_url,
            line_items=[
                {
                    "price_data": {
                        "currency": payment.currency.lower(),
                        "unit_amount": amount_minor_units,
                        "product_data": {
                            "name": f"Payment {payment.id}",
                        },
                    },
                    "quantity": 1,
                }
            ],
            metadata=metadata,
            payment_intent_data={
                "metadata": metadata,
            },
        )

    except stripe.error.StripeError as exc:
        logger.exception(
            "Stripe Checkout Session creation failed for payment %s: %s",
            payment.id,
            exc,
        )

        raise StripeWebhookError(
            f"Stripe Checkout Session creation failed: {exc}"
        ) from exc

    logger.info(
        "Stripe Checkout Session %s created for payment %s.",
        session.id,
        payment.id,
    )

    return session


def verify_and_construct_event(
    payload: bytes,
    signature_header: str,
) -> stripe.Event:
    """
    Verify the Stripe webhook signature and construct a trusted event.

    No webhook processing must occur before this function succeeds.
    """

    if not settings.STRIPE_WEBHOOK_SECRET:
        raise StripeWebhookError(
            "Stripe webhook secret is not configured "
            "(STRIPE_WEBHOOK_SECRET is empty)."
        )

    if not signature_header:
        raise StripeWebhookError(
            "Missing Stripe webhook signature."
        )

    try:
        event = stripe.Webhook.construct_event(
            payload,
            signature_header,
            settings.STRIPE_WEBHOOK_SECRET,
        )

    except ValueError as exc:
        logger.warning(
            "Stripe webhook rejected because the payload is invalid: %s",
            exc,
        )

        raise StripeWebhookError(
            "Invalid payload."
        ) from exc

    except stripe.error.SignatureVerificationError as exc:
        logger.warning(
            "Stripe webhook rejected because signature verification failed: %s",
            exc,
        )

        raise StripeWebhookError(
            "Invalid signature."
        ) from exc

    return event


def _resolve_payment_and_method(
    metadata: dict,
) -> tuple[Payment | None, PaymentMethod | None]:
    """
    Resolve the existing Payment and PaymentMethod from Stripe metadata.

    Tenant isolation is maintained through Payment.gym.

    Stripe webhooks do not go through the normal application tenant
    middleware, therefore the Payment's gym is the authoritative tenant
    context for webhook processing.
    """

    payment_id = metadata.get("payment_id")
    payment_method_id = metadata.get("payment_method_id")

    if not payment_id or not payment_method_id:
        return None, None

    payment = (
        Payment.objects
        .filter(pk=payment_id)
        .select_related("gym", "membership")
        .first()
    )

    if payment is None:
        return None, None

    payment_method = (
        PaymentMethod.objects
        .for_tenant(payment.gym)
        .filter(pk=payment_method_id)
        .first()
    )

    return payment, payment_method


def _already_processed(
    payment: Payment,
    external_reference: str | None,
) -> bool:
    """
    Check whether this Stripe reference has already been recorded.

    Stripe may deliver the same webhook more than once.
    """

    if not external_reference:
        return False

    return (
        Transaction.objects
        .for_tenant(payment.gym)
        .filter(
            payment=payment,
            reference_number=external_reference,
        )
        .exists()
    )


def _activate_membership_if_pending(
    membership: Membership | None,
) -> None:
    """
    Activate a membership after successful payment.

    Only PENDING memberships are transitioned to ACTIVE.

    Existing ACTIVE, EXPIRED, CANCELLED, or FROZEN memberships are
    deliberately left unchanged.
    """

    if membership is None:
        return

    if membership.status != Membership.Status.PENDING:
        return

    membership.status = Membership.Status.ACTIVE

    membership.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    logger.info(
        "Membership %s activated after successful Stripe payment.",
        membership.id,
    )


def _handle_checkout_session_completed(
    event_object: dict,
) -> None:
    """
    Process checkout.session.completed.

    A Checkout Session being completed is not by itself enough to
    trust the payment amount/status. Stripe's signed event must indicate
    that the Checkout Session is actually paid before FitNexus records
    the charge.
    """

    metadata = event_object.get("metadata") or {}

    payment, payment_method = _resolve_payment_and_method(metadata)

    if payment is None or payment_method is None:
        logger.error(
            "Stripe webhook checkout.session.completed could not "
            "resolve Payment/PaymentMethod from metadata: %s",
            metadata,
        )
        return

    payment_status = event_object.get("payment_status")

    if payment_status != "paid":
        logger.info(
            "Stripe Checkout Session %s completed but payment_status=%s. "
            "No successful transaction recorded.",
            event_object.get("id"),
            payment_status,
        )
        return

    external_reference = (
        event_object.get("payment_intent")
        or event_object.get("id")
    )

    if not external_reference:
        raise StripeWebhookError(
            "checkout.session.completed contained no payment reference."
        )

    with db_transaction.atomic():
        # Lock the Payment row so concurrent Stripe deliveries for the
        # same Payment cannot both pass the idempotency check.
        payment = (
            Payment.objects
            .select_for_update()
            .select_related("gym", "membership")
            .get(pk=payment.pk)
        )

        if _already_processed(
            payment,
            external_reference,
        ):
            logger.info(
                "Stripe reference %s has already been recorded "
                "for payment %s. Skipping duplicate webhook.",
                external_reference,
                payment.id,
            )
            return

        record_transaction(
            gym=payment.gym,
            payment=payment,
            payment_method=payment_method,
            transaction_type=Transaction.TransactionType.CHARGE,
            amount=payment.amount_due,
            currency=payment.currency,
            reference_number=external_reference,
            status=Transaction.Status.COMPLETED,
        )

        recalculate_payment_status(payment)

        payment.refresh_from_db(
            fields=["status"],
        )

        if payment.status == "paid":
            _activate_membership_if_pending(
                payment.membership,
            )

    logger.info(
        "Stripe payment %s completed successfully for payment %s.",
        external_reference,
        payment.id,
    )


def _handle_payment_failed(
    event_object: dict,
) -> None:
    """
    Process payment_intent.payment_failed.

    Stripe PaymentIntent metadata is used because this event does not
    provide checkout.session.client_reference_id.
    """

    metadata = event_object.get("metadata") or {}

    payment, payment_method = _resolve_payment_and_method(metadata)

    if payment is None or payment_method is None:
        logger.error(
            "Stripe webhook payment_intent.payment_failed could not "
            "resolve Payment/PaymentMethod from metadata: %s",
            metadata,
        )
        return

    external_reference = event_object.get("id")

    if not external_reference:
        raise StripeWebhookError(
            "payment_intent.payment_failed contained no event reference."
        )

    with db_transaction.atomic():
        payment = (
            Payment.objects
            .select_for_update()
            .select_related("gym", "membership")
            .get(pk=payment.pk)
        )

        if _already_processed(
            payment,
            external_reference,
        ):
            logger.info(
                "Stripe failed-payment event %s has already been "
                "recorded for payment %s. Skipping duplicate.",
                external_reference,
                payment.id,
            )
            return

        record_transaction(
            gym=payment.gym,
            payment=payment,
            payment_method=payment_method,
            transaction_type=Transaction.TransactionType.CHARGE,
            amount=payment.amount_due,
            currency=payment.currency,
            reference_number=external_reference,
            status=Transaction.Status.FAILED,
        )

        recalculate_payment_status(payment)

    logger.warning(
        "Stripe payment failed for payment %s (event %s).",
        payment.id,
        external_reference,
    )


def _handle_checkout_session_expired(
    event_object: dict,
) -> None:
    """
    Process checkout.session.expired.

    An expired Checkout Session means the customer did not complete
    the Checkout flow. It is recorded as a failed transaction using
    the existing transaction-status model.
    """

    metadata = event_object.get("metadata") or {}

    payment, payment_method = _resolve_payment_and_method(metadata)

    if payment is None or payment_method is None:
        logger.error(
            "Stripe webhook checkout.session.expired could not "
            "resolve Payment/PaymentMethod from metadata: %s",
            metadata,
        )
        return

    external_reference = event_object.get("id")

    if not external_reference:
        raise StripeWebhookError(
            "checkout.session.expired contained no event reference."
        )

    with db_transaction.atomic():
        payment = (
            Payment.objects
            .select_for_update()
            .select_related("gym", "membership")
            .get(pk=payment.pk)
        )

        if _already_processed(
            payment,
            external_reference,
        ):
            logger.info(
                "Stripe expired-session event %s has already been "
                "recorded for payment %s. Skipping duplicate.",
                external_reference,
                payment.id,
            )
            return

        record_transaction(
            gym=payment.gym,
            payment=payment,
            payment_method=payment_method,
            transaction_type=Transaction.TransactionType.CHARGE,
            amount=payment.amount_due,
            currency=payment.currency,
            reference_number=external_reference,
            status=Transaction.Status.FAILED,
        )

        recalculate_payment_status(payment)

    logger.info(
        "Stripe Checkout Session %s expired for payment %s.",
        external_reference,
        payment.id,
    )


EVENT_HANDLERS = {
    "checkout.session.completed": _handle_checkout_session_completed,
    "checkout.session.expired": _handle_checkout_session_expired,
    "payment_intent.payment_failed": _handle_payment_failed,
}


def process_webhook_event(
    event: stripe.Event,
) -> None:
    """
    Dispatch a verified Stripe event to its handler.

    Unknown Stripe events are intentionally ignored. They are not
    treated as successful or failed payments.
    """

    event_type = event["type"]

    handler = EVENT_HANDLERS.get(event_type)

    if handler is None:
        logger.info(
            "Stripe webhook received unhandled event type %s. "
            "Acknowledging without processing.",
            event_type,
        )
        return

    event_object = event["data"]["object"]

    try:
        handler(event_object)

    except Exception:
        logger.exception(
            "Stripe webhook processing failed for event %s (%s).",
            event.get("id"),
            event_type,
        )
        raise