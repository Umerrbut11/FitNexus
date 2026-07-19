"""
Class scheduling models.

Two distinct concepts, deliberately kept separate per the Phase 1
architecture note that recurring-class generation is "deceptively
complex" (timezones, DST, per-instance overrides) and must NOT be
computed live from a recurrence rule at query time:

  - ClassSchedule: the RULE ("every Monday 18:00, Yoga Flow").
    Weekly-only recurrence for MVP — full RRULE-style patterns are
    explicitly deferred to Phase 10 (Recurring Classes).
  - ClassSession: a concrete, dated, bookable OCCURRENCE. This is
    what `bookings` (the next app) will FK to. Generating sessions
    from a schedule is a service-layer concern for a later phase —
    this app only defines the schema both concepts need.

`classes` depends on `tenants` and `accounts` only. Per Phase 1's
dependency rule ("classes must never import from bookings"), nothing
here references bookings/attendance. The instructor FK points at
settings.AUTH_USER_MODEL directly (the same pattern already used by
Membership.user), not a not-yet-existing Trainer model — `trainers`
(built later) will add a richer profile on top of the same User row
without requiring any change here.
"""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel, UUIDPrimaryKeyModel


class ClassType(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A class a gym offers (e.g. "Yoga Flow", "CrossFit WOD"). Catalog
    entity — mirrors MembershipPlan's pattern. `is_active` retires a
    class type from being scheduled without breaking historical
    ClassSessions that reference it (PROTECT below).
    """

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    default_duration_minutes = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    default_capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "class type"
        verbose_name_plural = "class types"
        constraints = [
            models.UniqueConstraint(fields=["gym", "name"], name="uniq_classtype_gym_name"),
        ]
        indexes = [
            models.Index(fields=["gym", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.gym.name})"


class ClassSchedule(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A weekly recurrence rule for a ClassType — NOT a bookable object
    itself. ClassSession rows are materialized from this later (Phase
    10 service layer), one per matching calendar date. `is_active`
    pauses the rule (stops generating future sessions) without
    touching already-materialized ClassSessions.
    """

    class DayOfWeek(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    class_type = models.ForeignKey(ClassType, on_delete=models.PROTECT, related_name="schedules")
    instructor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="class_schedules")

    day_of_week = models.IntegerField(choices=DayOfWeek.choices, db_index=True)
    start_time = models.TimeField()
    duration_minutes = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text="Explicit override of class_type.default_duration_minutes for this recurring slot.",
    )
    capacity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text="Explicit override of class_type.default_capacity for this recurring slot.",
    )

    recurrence_start_date = models.DateField()
    recurrence_end_date = models.DateField(
        null=True,
        blank=True,
        help_text="Null means the schedule recurs indefinitely — a genuine, distinct state from having an end date.",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["day_of_week", "start_time"]
        verbose_name = "class schedule"
        verbose_name_plural = "class schedules"
        constraints = [
            models.CheckConstraint(
                check=models.Q(recurrence_end_date__isnull=True)
                | models.Q(recurrence_end_date__gte=models.F("recurrence_start_date")),
                name="classschedule_end_after_start",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "is_active"]),
            models.Index(fields=["gym", "day_of_week"]),
        ]

    def __str__(self) -> str:
        return f"{self.class_type.name} — {self.get_day_of_week_display()} {self.start_time}"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.class_type_id and self.gym_id and self.class_type.gym_id != self.gym_id:
            raise ValidationError({"class_type": "Class type must belong to the same gym as this schedule."})


class ClassSession(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A concrete, dated, bookable occurrence of a class. This is what
    the future `bookings` app FKs to — never ClassSchedule directly.

    Not soft-deleted: cancellation is modeled as status=CANCELLED,
    which already gives "removed but retained" semantics without a
    redundant deletion-state mechanism.

    `class_type`, `instructor`, and `capacity` are stored directly
    (not derived through `schedule`) because `schedule` is nullable
    (ad-hoc sessions) and because a substitute instructor or a later
    change to the schedule's capacity must not retroactively alter
    already-materialized sessions.
    """

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    class_type = models.ForeignKey(ClassType, on_delete=models.PROTECT, related_name="sessions")
    schedule = models.ForeignKey(
        ClassSchedule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sessions",
        help_text="Null for ad-hoc sessions created without a recurring schedule.",
    )
    instructor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="class_sessions")

    date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED, db_index=True)
    location = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["date", "start_time"]
        verbose_name = "class session"
        verbose_name_plural = "class sessions"
        constraints = [
            models.CheckConstraint(check=models.Q(end_time__gt=models.F("start_time")), name="classsession_end_after_start"),
            models.UniqueConstraint(
                fields=["gym", "instructor", "date", "start_time"],
                name="uniq_classsession_instructor_slot",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "date"]),
            models.Index(fields=["gym", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.class_type.name} — {self.date} {self.start_time}"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.end_time and self.start_time and self.end_time <= self.start_time:
            errors["end_time"] = "End time must be after start time."
        if self.class_type_id and self.gym_id and self.class_type.gym_id != self.gym_id:
            errors["class_type"] = "Class type must belong to the same gym as this session."
        if self.schedule_id and self.gym_id and self.schedule.gym_id != self.gym_id:
            errors["schedule"] = "Schedule must belong to the same gym as this session."
        if self.schedule_id and self.class_type_id and self.schedule.class_type_id != self.class_type_id:
            errors["schedule"] = "Schedule's class type must match this session's class type."
        if errors:
            raise ValidationError(errors)
