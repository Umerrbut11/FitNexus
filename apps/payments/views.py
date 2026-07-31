"""
Views for the Payments API.

Permission model, per the approved architecture:

  PaymentMethod:
    Any authenticated tenant role may view the catalog of accepted
    payment methods (staff need to see it to record a payment).
    Only Owner/Manager may create/modify/retire methods — this is
    gym configuration, not a front-desk or member concern, mirroring
    MembershipPlanViewSet's exact existing pattern.

  Payment:
    Owner/Manager/FrontDesk may view and manage every payment at the
    gym. A Member may view only their OWN payments (via their
    Membership), never anyone else's — mirrors MembershipViewSet's
    exact existing staff-vs-self pattern.
    Create: Owner/Manager/FrontDesk (approved Decision c).
    No update at all (Payment.status is exclusively computed by
    apps.payments.services.recalculate_payment_status(); amount_due/
    due_date are not editable after creation — the same "immutable
    after creation" principle Reports established for GeneratedReport).
    Delete (soft-delete): Owner/Manager only — a destructive
    financial operation, per Decision c.

  Transaction:
    Same staff-vs-self read split as Payment.
    Create: Owner/Manager/FrontDesk may record a CHARGE. Recording a
    REFUND is restricted to Owner/Manager only (approved Decision c)
    — checked explicitly in perform_create, since this depends on the
    request body's transaction_type, not something a static
    permission_classes list can express (same situation Bookings and
    Workouts solved the same way).
    No update at all — Transaction is "a single, immutable monetary
    event" per its own model docstring; a correction is a NEW
    Transaction (e.g. a refund reversing a charge), never an edit to
    an existing one.
    Delete (soft-delete, a "void"): Owner/Manager only, per Decision c
    — and since removing a completed transaction changes what's truly
    been paid, perform_destroy() always re-runs
    recalculate_payment_status() afterward, the same "one place only"
    guarantee record_transaction() provides on the create path.
"""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.core.permissions import IsTenantScoped
from apps.memberships.models import Payment, PaymentMethod, Transaction
from apps.payments.serializers import PaymentMethodSerializer, PaymentSerializer, TransactionSerializer
from apps.payments.services import record_transaction, recalculate_payment_status

STAFF_ROLES = ("owner", "manager", "front_desk")
FINANCIAL_STAFF_ROLES = ("owner", "manager", "front_desk")
DESTRUCTIVE_ROLES = ("owner", "manager")


class PaymentMethodViewSet(viewsets.ModelViewSet):
    serializer_class = PaymentMethodSerializer

    def get_queryset(self):
        return PaymentMethod.objects.for_tenant(self.request.tenant)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated(), IsTenantScoped()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*DESTRUCTIVE_ROLES)()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class PaymentViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "delete", "head", "options"]
    serializer_class = PaymentSerializer

    def get_queryset(self):
        queryset = Payment.objects.for_tenant(self.request.tenant).prefetch_related("transactions")
        if HasGymRole(*STAFF_ROLES)().has_permission(self.request, self):
            return queryset
        return queryset.filter(membership__user=self.request.user)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole(*STAFF_ROLES) | IsResourceOwner("membership__user"))(),
            ]
        if self.action == "create":
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*FINANCIAL_STAFF_ROLES)()]
        # destroy: a destructive financial operation.
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*DESTRUCTIVE_ROLES)()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class TransactionViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "delete", "head", "options"]
    serializer_class = TransactionSerializer

    def get_queryset(self):
        queryset = Transaction.objects.for_tenant(self.request.tenant).select_related("payment", "payment_method")
        if HasGymRole(*STAFF_ROLES)().has_permission(self.request, self):
            return queryset
        return queryset.filter(payment__membership__user=self.request.user)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole(*STAFF_ROLES) | IsResourceOwner("payment__membership__user"))(),
            ]
        if self.action == "create":
            # Broad gate here; the REFUND-specific narrowing to
            # Owner/Manager happens in perform_create, where
            # transaction_type is actually known.
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*FINANCIAL_STAFF_ROLES)()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*DESTRUCTIVE_ROLES)()]

    def perform_create(self, serializer):
        transaction_type = serializer.validated_data["transaction_type"]
        if transaction_type == Transaction.TransactionType.REFUND:
            if not HasGymRole(*DESTRUCTIVE_ROLES)().has_permission(self.request, self):
                self.permission_denied(self.request, message="Only Owner/Manager may record refunds.")

        created = record_transaction(
            gym=self.request.tenant,
            payment=serializer.validated_data["payment"],
            payment_method=serializer.validated_data["payment_method"],
            transaction_type=transaction_type,
            amount=serializer.validated_data["amount"],
            currency=serializer.validated_data.get("currency"),
            reference_number=serializer.validated_data.get("reference_number", ""),
            notes=serializer.validated_data.get("notes", ""),
        )
        # record_transaction() is the sole creation authority (per the
        # "one place only" requirement) — serializer.save() is
        # intentionally never called; serializer.instance is set
        # directly so the response reflects what was actually created.
        serializer.instance = created

    def perform_destroy(self, instance):
        payment = instance.payment
        instance.delete()
        recalculate_payment_status(payment)
