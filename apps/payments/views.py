"""
Views for the Payments API (payment methods, payments, staff-recorded transactions).

Online JazzCash / Easypaisa checkout lives in apps.payments.gateway_views.
"""

from django.db import transaction as db_transaction
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.core.idempotency import idempotent
from apps.core.permissions import IsTenantScoped
from apps.memberships.models import (
    Payment,
    PaymentMethod,
    Transaction,
)
from apps.payments.gateways.base import GatewayError
from apps.payments.gateways.registry import get_gateway
from apps.payments.checkout import outstanding_amount
from apps.payments.serializers import (
    PaymentMethodSerializer,
    RecordPaymentSerializer,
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

        if self.action in ("create", "record"):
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

    @idempotent  # checklist 2027-01-02: a repeated POST with the same Idempotency-Key makes one bill
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @action(detail=False, methods=["post"], url_path="record")
    @idempotent  # a double tap or a retry records the money once
    def record(self, request):
        """
        POST /api/v1/payments/record/ — front desk records money received
        (cash, bank transfer, or a transfer to the gym's own JazzCash /
        Easypaisa account), in one atomic step:

        1. the member's oldest bill that still has money owing is used; if
           there is none, a new bill for this amount (due today) is created;
        2. the money is recorded against it through the normal
           record_transaction service, so the bill status and the revenue
           figures update exactly as for any other payment.

        Paying more than is still owed on an open bill is refused (no silent
        over-payments); record the rest once the bill is cleared.
        """
        data = RecordPaymentSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        v = data.validated_data
        membership = v["membership"]
        gym = request.tenant

        with db_transaction.atomic():
            method = (
                PaymentMethod.objects.for_tenant(gym)
                .filter(method_type=v["method_type"], is_active=True)
                .order_by("created_at")
                .first()
            )
            if method is None:
                label = dict(RecordPaymentSerializer.METHOD_CHOICES)[v["method_type"]].split(" (")[0]
                if PaymentMethod.objects.for_tenant(gym).filter(display_name=label).exists():
                    label = f"{label} (desk)"
                method = PaymentMethod.objects.create(gym=gym, method_type=v["method_type"], display_name=label)

            open_bill = None
            candidates = (
                Payment.objects.for_tenant(gym)
                .select_for_update()
                .filter(membership=membership, status__in=[Payment.Status.PENDING, Payment.Status.PARTIALLY_PAID])
                .order_by("due_date", "created_at")
            )
            for candidate in candidates:
                if outstanding_amount(candidate) > 0:
                    open_bill = candidate
                    break

            if open_bill is not None:
                owed = outstanding_amount(open_bill)
                if v["amount"] > owed:
                    raise ValidationError(
                        {"amount": f"Only {open_bill.currency} {owed} is still owed on this member's open bill."}
                    )
                bill = open_bill
            else:
                bill = Payment.objects.create(
                    gym=gym,
                    membership=membership,
                    amount_due=v["amount"],
                    currency=membership.plan.currency or "PKR",
                    due_date=timezone.localdate(),
                )

            get_gateway(method.method_type).record_transaction(
                gym=gym,
                payment=bill,
                payment_method=method,
                transaction_type=Transaction.TransactionType.CHARGE,
                amount=v["amount"],
                currency=bill.currency,
                reference_number=v["reference_number"],
                notes=v["notes"],
            )
        bill.refresh_from_db()
        return Response(PaymentSerializer(bill, context={"request": request}).data, status=status.HTTP_201_CREATED)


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

    @idempotent  # checklist 2027-01-02: the same money is never recorded twice
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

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
