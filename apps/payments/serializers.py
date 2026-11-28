"""
Serializers for the Payments API.

`gym` never appears in any field here — always injected server-side
from `request.tenant` in the view's perform_create. `status` on both
Payment and Transaction is always read-only: Payment.status is
exclusively computed by
apps.payments.services.recalculate_payment_status(), and
Transaction.status is set at creation time by
apps.payments.services.record_transaction() — neither is ever
directly client-writable, matching the "one place only" requirement
from the approved architecture.
"""

from decimal import Decimal

from rest_framework import serializers

from apps.memberships.models import Membership, Payment, PaymentMethod, Transaction


class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = [
            "id",
            "method_type",
            "display_name",
            "provider_metadata",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_provider_metadata(self, value):
        """
        Security review 2026-11-28: payment methods are readable by every member
        (they choose how to pay), so this may only hold the public account
        details members need, e.g. {"account": "Meezan Bank A/C 0123, Title: Iron Gym"}.
        Gateway keys live in the server's .env, never here.
        """
        if not isinstance(value, dict) or set(value) - {"account"}:
            raise serializers.ValidationError('Only {"account": "..."} is allowed here.')
        account = value.get("account", "")
        if not isinstance(account, str) or len(account) > 150:
            raise serializers.ValidationError("Account details must be text of at most 150 characters.")
        return {"account": account.strip()} if account.strip() else {}

    def to_representation(self, instance):
        data = super().to_representation(instance)
        metadata = data.get("provider_metadata") or {}
        data["provider_metadata"] = {"account": metadata["account"]} if metadata.get("account") else {}
        return data

    def validate_display_name(self, display_name):
        """
        Pre-checks the (gym, display_name) uniqueness constraint
        explicitly — same reasoning as every other duplicate check in
        this project (TrainerSerializer, NotificationPreferenceSerializer,
        etc.): relying on the model's own full_clean()-raised
        ValidationError at save() time would surface as an unhandled
        500, not a clean 400.
        """
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            queryset = PaymentMethod.objects.for_tenant(request.tenant).filter(display_name=display_name)
            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError("A payment method with this display name already exists.")
        return display_name


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = [
            "id",
            "payment",
            "payment_method",
            "transaction_type",
            "status",
            "amount",
            "currency",
            "reference_number",
            "notes",
            "processed_at",
            "created_at",
        ]
        read_only_fields = ["id", "status", "processed_at", "created_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["payment"].queryset = Payment.objects.for_tenant(request.tenant)
            self.fields["payment_method"].queryset = PaymentMethod.objects.for_tenant(request.tenant).filter(
                is_active=True
            )

    def validate_payment(self, payment):
        request = self.context.get("request")
        if request is not None and payment.gym_id != request.tenant.id:
            raise serializers.ValidationError("Payment does not belong to this gym.")
        return payment

    def validate_payment_method(self, payment_method):
        request = self.context.get("request")
        if request is not None and payment_method.gym_id != request.tenant.id:
            raise serializers.ValidationError("Payment method does not belong to this gym.")
        return payment_method

    def validate_amount(self, amount):
        if amount <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return amount


class PaymentSerializer(serializers.ModelSerializer):
    transactions = TransactionSerializer(many=True, read_only=True)
    # Read-only display helpers for the web app's Payments page.
    member_name = serializers.SerializerMethodField()
    member_email = serializers.EmailField(source="membership.user.email", read_only=True)
    plan_name = serializers.CharField(source="membership.plan.name", read_only=True)
    outstanding = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id",
            "membership",
            "member_name",
            "member_email",
            "plan_name",
            "amount_due",
            "outstanding",
            "currency",
            "status",
            "due_date",
            "transactions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "status", "transactions", "created_at", "updated_at"]

    def get_member_name(self, payment) -> str:
        user = payment.membership.user if payment.membership_id else None
        if user is None:
            return ""
        return f"{user.first_name} {user.last_name}".strip() or user.email

    def get_outstanding(self, payment) -> str:
        from apps.payments.checkout import outstanding_amount

        return str(outstanding_amount(payment))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["membership"].queryset = Membership.objects.for_tenant(request.tenant)

    def validate_membership(self, membership):
        request = self.context.get("request")
        if request is not None and membership.gym_id != request.tenant.id:
            raise serializers.ValidationError("Membership does not belong to this gym.")
        return membership


class RecordPaymentSerializer(serializers.Serializer):
    """Input for POST /api/v1/payments/record/ — money staff received at the desk."""

    METHOD_CHOICES = [
        (PaymentMethod.MethodType.CASH, "Cash"),
        (PaymentMethod.MethodType.BANK_TRANSFER, "Bank transfer"),
        (PaymentMethod.MethodType.JAZZCASH, "JazzCash (sent to the gym's account)"),
        (PaymentMethod.MethodType.EASYPAISA, "Easypaisa (sent to the gym's account)"),
    ]

    membership = serializers.PrimaryKeyRelatedField(queryset=Membership.objects.none())
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    method_type = serializers.ChoiceField(choices=METHOD_CHOICES)
    reference_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["membership"].queryset = Membership.objects.for_tenant(request.tenant)
