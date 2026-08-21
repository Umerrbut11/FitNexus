"""Adapter around the existing FitNexus Stripe service implementation."""

from apps.payments.stripe_services import (
    create_checkout_session,
    process_webhook_event,
    verify_and_construct_event,
)

from .base import PaymentGateway


class StripeGateway(PaymentGateway):
    """Gateway adapter that delegates all Stripe behavior to stripe_services."""

    provider = "stripe"

    def create_checkout(
        self,
        *,
        payment,
        payment_method,
        success_url=None,
        cancel_url=None,
    ):
        if not success_url or not cancel_url:
            raise ValueError("success_url and cancel_url are required for Stripe checkout.")
        return create_checkout_session(
            payment,
            payment_method,
            success_url,
            cancel_url,
        )

    def verify_webhook(self, *, payload: bytes, signature_header: str):
        return verify_and_construct_event(payload, signature_header)

    def process_webhook(self, event):
        return process_webhook_event(event)
