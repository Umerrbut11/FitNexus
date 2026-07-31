"""
URL routing for the Payments API.

Mirrors the project-wide routing style exactly: a single DefaultRouter
registering each ViewSet at a flat, non-nested endpoint.
"""

from rest_framework.routers import DefaultRouter

from apps.payments.views import PaymentMethodViewSet, PaymentViewSet, TransactionViewSet

router = DefaultRouter()
router.register("payment-methods", PaymentMethodViewSet, basename="paymentmethod")
router.register("payments", PaymentViewSet, basename="payment")
router.register("transactions", TransactionViewSet, basename="transaction")

urlpatterns = router.urls
