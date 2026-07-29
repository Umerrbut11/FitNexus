"""
Reports app — one model: GeneratedReport.

This is deliberately NOT an analytics-style rejection. `analytics`
has no models because it has nothing to persist that isn't already a
fact owned by another app — any table there would be a recomputable
cache with no independent value. `GeneratedReport` is different: "who
requested this report, when, what type, what status, where's the
resulting file" is a genuinely new fact that exists nowhere else in
the schema — the same justification that already applies to
Transaction (a payment event) and CheckIn (a check-in event).

This model stores ONLY metadata about a report artifact. It contains
no PDF/Excel generation logic, no Celery task, no scheduling — those
are explicitly out of scope for this phase. `file` is nullable
because it doesn't exist until a future generation service completes
successfully.

Report types are limited to what existing apps can actually supply
data for — each ReportType maps directly to an existing
apps.analytics.services function (memberships/payments for REVENUE and
MEMBERSHIP_SUMMARY, attendance for ATTENDANCE, classes for CLASSES,
trainers for TRAINERS, bookings for BOOKINGS, workouts for WORKOUTS)
— no speculative categories invented ahead of the schema that would
back them.
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedSoftDeleteModel, UUIDPrimaryKeyModel


class GeneratedReport(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel):
    """
    A record of a single report generation event. Soft-deleted (never
    hard-deleted) — report generation history has the same audit value
    as every other event record in this schema (Transaction, CheckIn).
    """

    class ReportType(models.TextChoices):
        REVENUE = "revenue", "Revenue"
        ATTENDANCE = "attendance", "Attendance"
        MEMBERSHIP_SUMMARY = "membership_summary", "Membership Summary"
        CLASSES = "classes", "Classes"
        TRAINERS = "trainers", "Trainers"
        BOOKINGS = "bookings", "Bookings"
        WORKOUTS = "workouts", "Workouts"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        GENERATING = "generating", "Generating"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    report_type = models.CharField(max_length=30, choices=ReportType.choices, db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="generated_reports",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)

    period_start = models.DateField(
        null=True,
        blank=True,
        help_text="Null for report types that aren't period-bound (e.g. a current-state snapshot). "
        "Must be set together with period_end, or not at all.",
    )
    period_end = models.DateField(null=True, blank=True)

    file = models.FileField(
        upload_to="reports/%Y/%m/",
        null=True,
        blank=True,
        help_text="Populated once generation completes. Null while pending/generating/failed.",
    )
    error_message = models.TextField(blank=True, help_text="Populated when status is failed.")

    requested_at = models.DateTimeField(auto_now_add=True, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        verbose_name = "generated report"
        verbose_name_plural = "generated reports"
        constraints = [
            models.CheckConstraint(
                check=models.Q(period_start__isnull=True, period_end__isnull=True)
                | models.Q(period_start__isnull=False, period_end__isnull=False, period_end__gte=models.F("period_start")),
                name="generatedreport_period_both_or_neither_and_ordered",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "report_type"]),
            models.Index(fields=["gym", "status"]),
            models.Index(fields=["gym", "requested_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.get_report_type_display()} — {self.gym.name} ({self.get_status_display()})"

    def clean(self):
        from django.core.exceptions import ValidationError

        if bool(self.period_start) != bool(self.period_end):
            raise ValidationError(
                {"period_end": "period_start and period_end must both be set, or both left empty."}
            )
        if self.period_start and self.period_end and self.period_end < self.period_start:
            raise ValidationError({"period_end": "period_end must be on or after period_start."})
