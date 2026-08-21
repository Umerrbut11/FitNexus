"""
URL routing for the Payments API.

Existing payment ViewSets remain registered through the DefaultRouter.

Stripe endpoints:
    POST /stripe/create-checkout-session/
    POST /stripe/webhook/
"""

from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.payments.views import (
    CreateStripeCheckoutSessionView,
    PaymentMethodViewSet,
    PaymentViewSet,
    StripeWebhookView,
    TransactionViewSet,
)


router = DefaultRouter()

router.register(
    "payment-methods",
    PaymentMethodViewSet,
    basename="paymentmethod",
)

router.register(
    "payments",
    PaymentViewSet,
    basename="payment",
)

router.register(
    "transactions",
    TransactionViewSet,
    basename="transaction",
)


urlpatterns = router.urls + [
    path(
        "stripe/create-checkout-session/",
        CreateStripeCheckoutSessionView.as_view(),
        name="stripe-create-checkout-session",
    ),
    path(
        "stripe/webhook/",
        StripeWebhookView.as_view(),
        name="stripe-webhook",
    ),
]