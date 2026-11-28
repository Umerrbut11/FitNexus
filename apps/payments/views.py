"""
Views for the Payments API (payment methods, payments, staff-recorded transactions).

Online JazzCash / Easypaisa checkout lives in apps.payments.gateway_views.
"""

from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated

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
from apps.payments.services import recalculate_payment_status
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

        # Staff record money they received themselves (cash, bank slip, or a
        # transfer to the gym's own JazzCash / Easypaisa account). Online
        # gateway payments are recorded only by apps.payments.checkout after
        # the gateway result is verified.
        try:
            gateway = get_gateway(payment_method.method_type)
        except GatewayError as exc:
            raise ValidationError({"payment_method": str(exc)}) from exc

        created = gateway.record_transaction(
            gym=self.request.tenant,
            payment=serializer.validated_data["payment"],
            payment_method=payment_method,
            transaction_type=transaction_type,
            amount=serializer.validated_data["amount"],
            currency=serializer.validated_data.get("currency"),
            reference_number=serializer.validated_data.get("reference_number", ""),
            notes=serializer.validated_data.get("notes", ""),
        )

        serializer.instance = created

    def perform_destroy(self, instance):
        payment = instance.payment

        instance.delete()

        recalculate_payment_status(payment)
