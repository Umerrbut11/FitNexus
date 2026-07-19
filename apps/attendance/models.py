"""
Attendance / check-in model.

Deliberately does NOT duplicate Booking.status (which already has
ATTENDED/NO_SHOW — see bookings.models.Booking's docstring). CheckIn
models something Booking.status cannot: the physical entry event
itself, including facility-only check-ins with no class booking at
all (relevant for gym/CrossFit/boxing tenants with walk-in access, as
opposed to class-based studios).

Reconciling a CheckIn with its Booking's status (e.g. auto-marking
ATTENDED) is a future service-layer concern, not implemented here —
same database/business-logic separation already applied throughout
Phase 3.
"""

from django.conf import settings
from django.db import models

from apps.bookings.models import Booking
from apps.core.models import TenantScopedSoftDeleteModel, UUIDPrimaryKeyModel


class CheckIn(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel):
    """
    A record of a member physically checking in. Soft-deleted (never
    hard-deleted) — attendance history has the same audit/reporting
    value as Booking, Membership, Payment, and Transaction.
    """

    class Method(models.TextChoices):
        MANUAL = "manual", "Manual (Front Desk)"
        SELF_SERVICE = "self_service", "Self-Service"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="check_ins",
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.PROTECT,
        related_name="check_ins",
        null=True,
        blank=True,
        help_text="Null for facility-only check-ins not tied to a specific class booking.",
    )
    checked_in_at = models.DateTimeField(auto_now_add=True, db_index=True)
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.MANUAL)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="check_ins_processed",
        null=True,
        blank=True,
        help_text="Staff member who processed a manual check-in. Null for self-service.",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-checked_in_at"]
        verbose_name = "check-in"
        verbose_name_plural = "check-ins"
        constraints = [
            models.UniqueConstraint(
                fields=["booking"],
                condition=models.Q(booking__isnull=False),
                name="uniq_checkin_per_booking",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "user"]),
            models.Index(fields=["gym", "checked_in_at"]),
        ]

    def __str__(self) -> str:
        target = self.booking.session.class_type.name if self.booking_id else "facility"
        return f"{self.user} — {target} @ {self.checked_in_at:%Y-%m-%d %H:%M}"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.booking_id and self.gym_id and self.booking.gym_id != self.gym_id:
            errors["booking"] = "Booking must belong to the same gym as this check-in."
        if self.booking_id and self.user_id and self.booking.user_id != self.user_id:
            errors["booking"] = "Booking must belong to the same user as this check-in."
        if self.method == self.Method.SELF_SERVICE and self.checked_in_by_id:
            errors["checked_in_by"] = "Self-service check-ins must not have a staff member recorded."
        if self.method == self.Method.MANUAL and not self.checked_in_by_id:
            errors["checked_in_by"] = "Manual check-ins must record which staff member processed them."
        if errors:
            raise ValidationError(errors)
