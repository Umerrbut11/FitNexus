"""
Views for the Payments API.

Existing payment and transaction ViewSets are preserved.
"""

from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.core.permissions import IsTenantScoped
from apps.memberships.models import (
    Payment,
    PaymentMethod,
    Transaction,
)
from apps.payments.gateways.base import GatewayError
from apps.payments.gateways.registry import get_gateway
from apps.payments.serializers import (
    PaymentMethodSerializer,
    PaymentSerializer,
    TransactionSerializer,
)
from apps.payments.services import (
    record_transaction,
    recalculate_payment_status,
)
STAFF_ROLES = (
    "owner",
    "manager",
    "front_desk",
)

FINANCIAL_STAFF_ROLES = (
    "owner",
    "manager",
    "front_desk",
)

DESTRUCTIVE_ROLES = (
    "owner",
    "manager",
)


class PaymentMethodViewSet(viewsets.ModelViewSet):
    serializer_class = PaymentMethodSerializer

    def get_queryset(self):
        return PaymentMethod.objects.for_tenant(
            self.request.tenant
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
            ]

        return [
            IsAuthenticated(),
            IsTenantScoped(),
            HasGymRole(*DESTRUCTIVE_ROLES)(),
        ]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class PaymentViewSet(viewsets.ModelViewSet):
    http_method_names = [
        "get",
        "post",
        "delete",
        "head",
        "options",
    ]

    serializer_class = PaymentSerializer

    def get_queryset(self):
        queryset = (
            Payment.objects
            .for_tenant(self.request.tenant)
            .prefetch_related("transactions")
        )

        if HasGymRole(*STAFF_ROLES)().has_permission(
            self.request,
            self,
        ):
            return queryset

        return queryset.filter(
            membership__user=self.request.user
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (
                    HasGymRole(*STAFF_ROLES)
                    | IsResourceOwner("membership__user")
                )(),
            ]

        if self.action == "create":
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                HasGymRole(*FINANCIAL_STAFF_ROLES)(),
            ]

        return [
            IsAuthenticated(),
            IsTenantScoped(),
            HasGymRole(*DESTRUCTIVE_ROLES)(),
        ]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class TransactionViewSet(viewsets.ModelViewSet):
    http_method_names = [
        "get",
        "post",
        "delete",
        "head",
        "options",
    ]

    serializer_class = TransactionSerializer

    def get_queryset(self):
        queryset = (
            Transaction.objects
            .for_tenant(self.request.tenant)
            .select_related(
                "payment",
                "payment_method",
            )
        )

        if HasGymRole(*STAFF_ROLES)().has_permission(
            self.request,
            self,
        ):
            return queryset

        return queryset.filter(
            payment__membership__user=self.request.user
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (
                    HasGymRole(*STAFF_ROLES)
                    | IsResourceOwner(
                        "payment__membership__user"
                    )
                )(),
            ]

        if self.action == "create":
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                HasGymRole(*FINANCIAL_STAFF_ROLES)(),
            ]

        return [
            IsAuthenticated(),
            IsTenantScoped(),
            HasGymRole(*DESTRUCTIVE_ROLES)(),
        ]

    def perform_create(self, serializer):
        transaction_type = serializer.validated_data[
            "transaction_type"
        ]

        if transaction_type == Transaction.TransactionType.REFUND:
            if not HasGymRole(
                *DESTRUCTIVE_ROLES
            )().has_permission(
                self.request,
                self,
            ):
                self.permission_denied(
                    self.request,
                    message=(
                        "Only Owner/Manager may record refunds."
                    ),
                )

        payment_method = serializer.validated_data["payment_method"]

        # Manual payment methods now go through the gateway abstraction.
        # Stripe transactions continue to be created by the existing
        # Stripe webhook flow, so their existing manual transaction path
        # remains unchanged in this step.
        if payment_method.method_type in (
            PaymentMethod.MethodType.CASH,
            PaymentMethod.MethodType.BANK_TRANSFER,
            PaymentMethod.MethodType.JAZZCASH,
            PaymentMethod.MethodType.EASYPAISA,
        ):
            gateway = get_gateway(payment_method.method_type)

            created = gateway.record_transaction(
                gym=self.request.tenant,
                payment=serializer.validated_data["payment"],
                payment_method=payment_method,
                transaction_type=transaction_type,
                amount=serializer.validated_data["amount"],
                currency=serializer.validated_data.get("currency"),
                reference_number=serializer.validated_data.get(
                    "reference_number",
                    "",
                ),
                notes=serializer.validated_data.get(
                    "notes",
                    "",
                ),
            )
        else:
            # Preserve the existing Stripe transaction path for now.
            created = record_transaction(
                gym=self.request.tenant,
                payment=serializer.validated_data["payment"],
                payment_method=payment_method,
                transaction_type=transaction_type,
                amount=serializer.validated_data["amount"],
                currency=serializer.validated_data.get("currency"),
                reference_number=serializer.validated_data.get(
                    "reference_number",
                    "",
                ),
                notes=serializer.validated_data.get(
                    "notes",
                    "",
                ),
            )

        serializer.instance = created

    def perform_destroy(self, instance):
        payment = instance.payment

        instance.delete()

        recalculate_payment_status(payment)


class CreateStripeCheckoutSessionView(APIView):
    """
    Creates a Stripe Checkout Session for an existing Payment.

    Expected request body:

        {
            "payment_id": "<payment UUID>"
        }

    The Payment is resolved through the authenticated user's
    current tenant.

    The active Stripe PaymentMethod is also resolved from the
    same tenant. This prevents one gym from accidentally using
    another gym's Stripe configuration.
    """

    permission_classes = [
        IsAuthenticated,
        IsTenantScoped,
    ]

    def post(self, request, *args, **kwargs):
        payment_id = request.data.get("payment_id")

        if not payment_id:
            return Response(
                {
                    "detail": "payment_id is required.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Resolve the Payment inside the current tenant.
        payment = (
            Payment.objects
            .for_tenant(request.tenant)
            .select_related("membership")
            .filter(pk=payment_id)
            .first()
        )

        if payment is None:
            return Response(
                {
                    "detail": "Payment not found.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        # Staff may initiate Checkout for payments they manage.
        # Members may only pay their own payment.
        is_staff = HasGymRole(
            *STAFF_ROLES
        )().has_permission(
            request,
            self,
        )

        if not is_staff:
            if (
                not payment.membership
                or payment.membership.user_id
                != request.user.id
            ):
                return Response(
                    {
                        "detail": (
                            "You do not have permission "
                            "to pay this payment."
                        ),
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Resolve the active Stripe PaymentMethod for THIS gym.
        payment_method = (
            PaymentMethod.objects
            .for_tenant(request.tenant)
            .filter(
                method_type=PaymentMethod.MethodType.STRIPE,
                is_active=True,
            )
            .first()
        )

        if payment_method is None:
            return Response(
                {
                    "detail": (
                        "No active Stripe payment method "
                        "is configured for this gym."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        success_url = request.data.get("success_url")
        cancel_url = request.data.get("cancel_url")

        if not success_url:
            success_url = (
                "http://localhost:8000/payments/success/"
                "?session_id={CHECKOUT_SESSION_ID}"
            )

        if not cancel_url:
            cancel_url = (
                "http://localhost:8000/payments/cancel/"
            )

        try:
            gateway = get_gateway(payment_method.method_type)
            session = gateway.create_checkout(
                payment=payment,
                payment_method=payment_method,
                success_url=success_url,
                cancel_url=cancel_url,
            )

        except GatewayError as exc:
            return Response(
                {
                    "detail": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "checkout_url": session.url,
                "session_id": session.id,
                "payment_id": str(payment.id),
            },
            status=status.HTTP_200_OK,
        )


class StripeWebhookView(APIView):
    """
    Global Stripe webhook endpoint.

    Stripe does not authenticate through the normal Django
    user/tenant middleware.

    Authentication is performed exclusively by verifying
    Stripe's signed webhook payload.
    """

    permission_classes = [
        AllowAny,
    ]

    def post(self, request, *args, **kwargs):
        signature_header = request.META.get(
            "HTTP_STRIPE_SIGNATURE",
            "",
        )

        try:
            gateway = get_gateway(PaymentMethod.MethodType.STRIPE)
            event = gateway.verify_webhook(
                payload=request.body,
                signature_header=signature_header,
            )

            gateway.process_webhook(event)

        except GatewayError as exc:
            return Response(
                {
                    "detail": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception:
            return Response(
                {
                    "detail": (
                        "Stripe webhook processing failed."
                    ),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "status": "success",
            },
            status=status.HTTP_200_OK,
        )