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

    class Meta:
        model = Payment
        fields = [
            "id",
            "membership",
            "amount_due",
            "currency",
            "status",
            "due_date",
            "transactions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "status", "transactions", "created_at", "updated_at"]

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
