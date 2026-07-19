"""
Trainer profile models.

Trainer is a per-gym PROFILE layered on top of accounts.User — it does
NOT replace User as the FK target for ClassSchedule.instructor /
ClassSession.instructor (both continue to reference User directly, as
decided when `classes` was built). Trainer is descriptive/directory
data; it is not an access-control gate on who can be scheduled to
teach — that's a future service-layer/permission concern (Phase 4).

`trainers` depends on `tenants` and `accounts` only, per Phase 1's
dependency table. It deliberately does NOT import from `classes` (see
the DayOfWeek duplication note below) to avoid introducing a new
domain-to-domain coupling for a trivial shared enum.
"""

from django.core.validators import MinValueValidator
from django.db import models

from apps.accounts.models import User
from apps.core.models import TenantScopedModel, TimeStampedModel, UUIDPrimaryKeyModel


class Trainer(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A User's trainer profile at a specific Gym. One person can hold
    separate Trainer profiles at different gyms (or be a trainer at
    one gym and unrelated at another) — profiles are per-tenant, not
    platform-wide, mirroring Membership.user's reasoning.

    `is_active` retires a profile (e.g. trainer left the gym) without
    touching historical ClassSchedule/ClassSession rows that still
    reference the underlying User as instructor.
    """

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="trainer_profiles")
    bio = models.TextField(blank=True)
    specialties = models.TextField(
        blank=True,
        help_text="Free-text summary, e.g. 'Yoga, HIIT, Nutrition Coaching'. Not a normalized tag list — MVP scope.",
    )
    years_of_experience = models.PositiveIntegerField(default=0, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["user__username"]
        verbose_name = "trainer"
        verbose_name_plural = "trainers"
        constraints = [
            models.UniqueConstraint(fields=["gym", "user"], name="uniq_trainer_gym_user"),
        ]
        indexes = [
            models.Index(fields=["gym", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.gym.name}"


class Certification(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A single certification held by a Trainer. One-to-many (not M2M
    to a shared catalog) — each row is its own issuance event with
    its own dates, so renewals are additional rows, not overwrites,
    preserving history.
    """

    trainer = models.ForeignKey(Trainer, on_delete=models.CASCADE, related_name="certifications")
    name = models.CharField(max_length=150, help_text="e.g. 'NASM Certified Personal Trainer'.")
    issuing_body = models.CharField(max_length=150, blank=True)
    credential_id = models.CharField(max_length=100, blank=True, help_text="Verification/reference number, if any.")
    issued_date = models.DateField()
    expiry_date = models.DateField(
        null=True,
        blank=True,
        help_text="Null means this certification does not expire — a genuine, distinct state.",
    )

    class Meta:
        ordering = ["-issued_date"]
        verbose_name = "certification"
        verbose_name_plural = "certifications"
        constraints = [
            models.UniqueConstraint(
                fields=["trainer", "name", "issued_date"],
                name="uniq_certification_trainer_name_issued",
            ),
            models.CheckConstraint(
                check=models.Q(expiry_date__isnull=True) | models.Q(expiry_date__gt=models.F("issued_date")),
                name="certification_expiry_after_issued",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "trainer"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} — {self.trainer.user}"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.trainer_id and self.gym_id and self.trainer.gym_id != self.gym_id:
            raise ValidationError({"trainer": "Trainer must belong to the same gym as this certification."})


class TrainerAvailability(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A recurring weekly window during which a Trainer is available to
    teach/train at a gym. Distinct from ClassSchedule: this describes
    when a trainer COULD be booked, not a specific class occurring.

    DayOfWeek is deliberately duplicated from classes.ClassSchedule
    rather than imported — see the module docstring and the
    accompanying response for why.
    """

    class DayOfWeek(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    trainer = models.ForeignKey(Trainer, on_delete=models.CASCADE, related_name="availability_slots")
    day_of_week = models.IntegerField(choices=DayOfWeek.choices, db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["day_of_week", "start_time"]
        verbose_name = "trainer availability"
        verbose_name_plural = "trainer availability"
        constraints = [
            models.CheckConstraint(check=models.Q(end_time__gt=models.F("start_time")), name="availability_end_after_start"),
            models.UniqueConstraint(
                fields=["trainer", "day_of_week", "start_time"],
                name="uniq_availability_trainer_day_start",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "trainer", "day_of_week"]),
        ]

    def __str__(self) -> str:
        return f"{self.trainer.user} — {self.get_day_of_week_display()} {self.start_time}-{self.end_time}"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.end_time and self.start_time and self.end_time <= self.start_time:
            errors["end_time"] = "End time must be after start time."
        if self.trainer_id and self.gym_id and self.trainer.gym_id != self.gym_id:
            errors["trainer"] = "Trainer must belong to the same gym as this availability slot."
        if errors:
            raise ValidationError(errors)
