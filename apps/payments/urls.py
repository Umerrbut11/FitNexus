"""
URL routing for the Payments API.

Online checkout routes are listed BEFORE the router so that they are never
captured by the router's detail routes.
"""

from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.payments.gateway_views import (
    CheckoutListView,
    EasypaisaReturnView,
    EasypaisaStep1View,
    JazzCashReturnView,
    StartCheckoutView,
    VerifyCheckoutView,
)
from apps.payments.views import (
    PaymentMethodViewSet,
    PaymentViewSet,
    TransactionViewSet,
)

router = DefaultRouter()
router.register("payment-methods", PaymentMethodViewSet, basename="paymentmethod")
router.register("payments", PaymentViewSet, basename="payment")
router.register("transactions", TransactionViewSet, basename="transaction")

urlpatterns = [
    path("gateway/checkout/", StartCheckoutView.as_view(), name="gateway-checkout"),
    path("gateway/checkouts/", CheckoutListView.as_view(), name="gateway-checkouts"),
    path("gateway/checkouts/<uuid:pk>/verify/", VerifyCheckoutView.as_view(), name="gateway-checkout-verify"),
    path("gateway/jazzcash/return/", JazzCashReturnView.as_view(), name="jazzcash-return"),
    path("gateway/easypaisa/step1/", EasypaisaStep1View.as_view(), name="easypaisa-step1"),
    path("gateway/easypaisa/return/", EasypaisaReturnView.as_view(), name="easypaisa-return"),
] + router.urls
