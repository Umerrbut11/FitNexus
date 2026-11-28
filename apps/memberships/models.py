"""
Membership and payment models.

Payment architecture is deliberately provider-agnostic per the
approved Phase 1 decision:

- MVP supports manual payment tracking plus JazzCash and Easypaisa hosted checkout.
- Payment / PaymentMethod / Transaction are generic constructs.
- Provider-specific data (gateway references, callback payloads, etc.)
  belongs in PaymentMethod.provider_metadata.
- Payment and Transaction are separate models so retries and refunds
  remain additional Transaction rows against an existing Payment.

This module is database layer only — no services, no signals, no
business logic beyond field-level validation.
"""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import (
    TenantScopedModel,
    TenantScopedSoftDeleteModel,
    TimeStampedModel,
    UUIDPrimaryKeyModel,
)


class MembershipPlan(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A plan a gym offers for sale (e.g. "Monthly Unlimited",
    "10-Class Pack"). `duration_days` is the authoritative field for
    computing a Membership's `end_date`; `billing_interval` is a
    separate categorization used for display/grouping and for future
    recurring-billing interval mapping — the two are not redundant.
    """

    class BillingInterval(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        SEMI_ANNUAL = "semi_annual", "Semi-Annual"
        ANNUAL = "annual", "Annual"
        ONE_TIME = "one_time", "One-Time"

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    currency = models.CharField(
        max_length=3,
        default="PKR",
        help_text="ISO 4217 currency code.",
    )

    billing_interval = models.CharField(
        max_length=20,
        choices=BillingInterval.choices,
    )

    duration_days = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text=(
            "Authoritative duration used to compute a Membership's "
            "end_date."
        ),
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text=(
            "Inactive plans are retired from sale but preserved for "
            "existing Memberships' history."
        ),
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "membership plan"
        verbose_name_plural = "membership plans"
        constraints = [
            models.UniqueConstraint(
                fields=["gym", "name"],
                name="uniq_membershipplan_gym_name",
            ),
            models.CheckConstraint(
                check=models.Q(price__gte=0),
                name="membershipplan_price_non_negative",
            ),
            models.CheckConstraint(
                check=models.Q(duration_days__gte=1),
                name="membershipplan_duration_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["gym", "is_active"],
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.gym.name})"


class Membership(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel):
    """
    A specific User's subscription to a MembershipPlan at a specific
    Gym. Soft-deleted (never hard-deleted) because it's a
    business/billing record.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        FROZEN = "frozen", "Frozen"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    plan = models.ForeignKey(
        MembershipPlan,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    start_date = models.DateField()

    end_date = models.DateField(
        help_text=(
            "Computed at creation as start_date + plan.duration_days; "
            "adjustable for freezes/extensions."
        ),
    )

    auto_renew = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date"]
        verbose_name = "membership"
        verbose_name_plural = "memberships"
        constraints = [
            models.CheckConstraint(
                check=models.Q(end_date__gt=models.F("start_date")),
                name="membership_end_after_start",
            ),
        ]
        indexes = [
            models.Index(
                fields=["gym", "status"],
            ),
            models.Index(
                fields=["gym", "end_date"],
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.plan.name}"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}

        if (
            self.end_date
            and self.start_date
            and self.end_date <= self.start_date
        ):
            errors["end_date"] = "End date must be after start date."

        if self.plan_id and self.gym_id and self.plan.gym_id != self.gym_id:
            errors["plan"] = "Plan must belong to the same gym as this membership."

        if errors:
            raise ValidationError(errors)


class PaymentMethod(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A gym-configured way to accept payment.

    Supported methods:
    - Cash
    - Bank Transfer
    - Easypaisa
    - JazzCash

    Gateway merchant credentials are NOT stored here: they come from the
    environment (see config/settings/base.py, PAYMENT GATEWAYS), so they
    never appear in API responses or database dumps.
    """

    class MethodType(models.TextChoices):
        CASH = "cash", "Cash"
        BANK_TRANSFER = "bank_transfer", "Bank Transfer"
        EASYPAISA = "easypaisa", "Easypaisa"
        JAZZCASH = "jazzcash", "JazzCash"

    method_type = models.CharField(
        max_length=20,
        choices=MethodType.choices,
    )

    display_name = models.CharField(
        max_length=100,
        help_text=(
            "e.g. 'HBL Bank Transfer' or 'JazzCash Online Payment', "
            "shown to staff when recording or managing a payment method."
        ),
    )

    provider_metadata = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Non-secret provider data, e.g. a wallet account title. "
            "Never put merchant passwords or keys here."
        ),
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    class Meta:
        ordering = ["display_name"]
        verbose_name = "payment method"
        verbose_name_plural = "payment methods"
        constraints = [
            models.UniqueConstraint(
                fields=["gym", "display_name"],
                name="uniq_paymentmethod_gym_display_name",
            ),
        ]
        indexes = [
            models.Index(
                fields=["gym", "is_active"],
            ),
        ]

    def __str__(self) -> str:
        return f"{self.display_name} ({self.get_method_type_display()})"


class Payment(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel):
    """
    What is owed for a Membership.

    A Payment can accumulate multiple Transactions over time
    (partial payment, retry after failure, refund) without the
    Payment record itself being rewritten.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    amount_due = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    currency = models.CharField(
        max_length=3,
        default="PKR",
        help_text="ISO 4217 currency code.",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    due_date = models.DateField()

    class Meta:
        ordering = ["-due_date"]
        verbose_name = "payment"
        verbose_name_plural = "payments"
        constraints = [
            models.CheckConstraint(
                check=models.Q(amount_due__gte=0),
                name="payment_amount_due_non_negative",
            ),
        ]
        indexes = [
            models.Index(
                fields=["gym", "status"],
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Payment {self.id} — {self.membership} "
            f"({self.get_status_display()})"
        )

    def clean(self):
        from django.core.exceptions import ValidationError

        if (
            self.membership_id
            and self.gym_id
            and self.membership.gym_id != self.gym_id
        ):
            raise ValidationError(
                {
                    "membership": (
                        "Membership must belong to the same gym "
                        "as this payment."
                    )
                }
            )


class Transaction(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel):
    """
    A single, immutable monetary event against a Payment — a charge
    or a refund, recorded via a specific PaymentMethod.

    Multiple Transactions per Payment make refunds and failed-payment
    retries additive rather than requiring Payment schema changes.
    """

    class TransactionType(models.TextChoices):
        CHARGE = "charge", "Charge"
        REFUND = "refund", "Refund"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    payment = models.ForeignKey(
        Payment,
        on_delete=models.CASCADE,
        related_name="transactions",
    )

    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name="transactions",
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices,
        default=TransactionType.CHARGE,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )

    currency = models.CharField(
        max_length=3,
        default="PKR",
        help_text="ISO 4217 currency code.",
    )

    reference_number = models.CharField(
        max_length=100,
        blank=True,
        help_text=(
            "Payment reference such as a bank slip, JazzCash "
            "transaction ID, or Easypaisa order reference."
        ),
    )

    notes = models.TextField(blank=True)

    processed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "Set once the transaction moves out of pending — "
            "null while pending is a genuine, distinct state."
        ),
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "transaction"
        verbose_name_plural = "transactions"
        constraints = [
            models.CheckConstraint(
                check=models.Q(amount__gt=0),
                name="transaction_amount_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["gym", "status"],
            ),
            models.Index(
                fields=["payment"],
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.get_transaction_type_display()} of "
            f"{self.amount} {self.currency} — "
            f"{self.get_status_display()}"
        )

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}

        if (
            self.payment_id
            and self.gym_id
            and self.payment.gym_id != self.gym_id
        ):
            errors["payment"] = (
                "Payment must belong to the same gym as this transaction."
            )

        if (
            self.payment_method_id
            and self.gym_id
            and self.payment_method.gym_id != self.gym_id
        ):
            errors["payment_method"] = (
                "Payment method must belong to the same gym "
                "as this transaction."
            )

        if errors:
            raise ValidationError(errors)


class GatewayCheckout(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    One attempt to pay a Payment online through JazzCash or Easypaisa.

    Created by FitNexus BEFORE the customer is sent to the gateway, so the
    amount, payment and gym are fixed on our side. When the gateway sends
    the customer back, the result is matched by `reference` and checked
    against this row: a callback can never change which payment is paid
    or how much is credited.

    A completed Transaction is created only after the result is verified
    (JazzCash: pp_SecureHash; Easypaisa: server-to-server status inquiry).
    """

    class Provider(models.TextChoices):
        JAZZCASH = "jazzcash", "JazzCash"
        EASYPAISA = "easypaisa", "Easypaisa"

    class Status(models.TextChoices):
        INITIATED = "initiated", "Initiated"
        AWAITING_VERIFICATION = "awaiting_verification", "Awaiting verification"
        PENDING = "pending", "Pending at gateway"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="gateway_checkouts",
    )
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name="gateway_checkouts",
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    provider = models.CharField(max_length=20, choices=Provider.choices)
    reference = models.CharField(
        max_length=20,
        unique=True,
        help_text="Our order reference sent to the gateway (pp_TxnRefNo / orderRefNum).",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    currency = models.CharField(max_length=3, default="PKR")
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.INITIATED,
        db_index=True,
    )
    gateway_code = models.CharField(max_length=20, blank=True)
    gateway_message = models.CharField(max_length=255, blank=True)
    gateway_reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="The gateway's own transaction ID, when it returns one.",
    )
    raw_response = models.JSONField(
        default=dict,
        blank=True,
        help_text="Callback fields as received (secrets removed).",
    )
    transaction = models.OneToOneField(
        Transaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="gateway_checkout",
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "gateway checkout"
        verbose_name_plural = "gateway checkouts"
        constraints = [
            models.CheckConstraint(
                check=models.Q(amount__gt=0),
                name="gatewaycheckout_amount_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "status"]),
            models.Index(fields=["payment"]),
        ]

    def __str__(self) -> str:
        return f"{self.get_provider_display()} {self.reference} ({self.get_status_display()})"

