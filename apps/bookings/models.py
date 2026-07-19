"""
Booking model.

`bookings` depends on `classes` and `memberships` (both already
built) and is depended on by nothing yet built — `attendance` (a
later app) will read/transition Booking.status rather than owning a
parallel attendance fact, avoiding two sources of truth for "did this
person show up".

Capacity/overbooking enforcement is deliberately NOT implemented as a
database CheckConstraint here — a CHECK cannot validate against an
aggregate of sibling rows (count of confirmed bookings vs session
capacity) in either PostgreSQL or SQLite. That enforcement belongs in
a future service-layer transaction (SELECT ... FOR UPDATE + count-and-
create). What this schema provides is the indexed query surface
(gym, session, status) that service will need, and the one invariant
a database CAN correctly enforce: a user cannot book the same session
twice.

Waitlisting is intentionally not modeled at all (not even a status
value) — see the domain analysis in the accompanying response.
"""

from django.conf import settings
from django.db import models

from apps.classes.models import ClassSession
from apps.core.models import TenantScopedSoftDeleteModel, UUIDPrimaryKeyModel
from apps.memberships.models import Membership


class Booking(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel):
    """
    A User's booking into a specific ClassSession. Soft-deleted (never
    hard-deleted) because it's a business record with reporting/audit
    value — the same reasoning already applied to Membership/Payment/
    Transaction in `memberships`.

    Cancellation and the attendance hand-off are both modeled as
    `status` transitions rather than separate models — see the domain
    analysis for why.
    """

    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"
        ATTENDED = "attended", "Attended"
        NO_SHOW = "no_show", "No Show"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    session = models.ForeignKey(
        ClassSession,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="bookings",
        null=True,
        blank=True,
        help_text="Null for drop-in bookings paid outside a membership (e.g. a manual cash payment at the desk).",
    )

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    booked_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True, help_text="Set only when status transitions to cancelled.")
    cancellation_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-booked_at"]
        verbose_name = "booking"
        verbose_name_plural = "bookings"
        constraints = [
            models.UniqueConstraint(
                fields=["gym", "user", "session"],
                name="uniq_booking_user_session",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "status"]),
            models.Index(fields=["gym", "session", "status"]),
            models.Index(fields=["gym", "user", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.session} ({self.get_status_display()})"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.session_id and self.gym_id and self.session.gym_id != self.gym_id:
            errors["session"] = "Session must belong to the same gym as this booking."
        if self.membership_id and self.gym_id and self.membership.gym_id != self.gym_id:
            errors["membership"] = "Membership must belong to the same gym as this booking."
        if self.membership_id and self.user_id and self.membership.user_id != self.user_id:
            errors["membership"] = "Membership must belong to the same user as this booking."
        if self.status == self.Status.CANCELLED and not self.cancelled_at:
            errors["cancelled_at"] = "cancelled_at must be set when status is cancelled."
        if errors:
            raise ValidationError(errors)
