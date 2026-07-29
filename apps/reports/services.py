"""
Services layer for the Reports API.

This module deliberately contains ZERO aggregation logic — every
number a report ever shows comes from apps.analytics.services,
imported and called directly. This file's only job is orchestration:
map a ReportType to the matching Analytics function, drive
GeneratedReport's status lifecycle, and persist the computed result as
an immutable JSON snapshot.

Snapshot storage design (approved architecture decision): rather than
adding a JSONField to GeneratedReport, the computed data is written as
a `.json` file into the model's EXISTING `file` field. This achieves
immutability (a saved file's bytes don't change when the underlying
Membership/Transaction/etc. rows are later edited) with zero model
changes for this decision, and — importantly — means the future
transition to real PDF/Excel export changes only what bytes get
written to this same field, not the model, the serializer's file
handling, or the API response shape.
"""

import json
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.analytics import services as analytics_services
from apps.reports.models import GeneratedReport
from apps.trainers.models import Trainer

BUSINESS_ROLES = ("owner", "manager")
OPERATIONAL_ROLES = ("owner", "manager", "front_desk")
TRAINER_SCOPED_ROLES = ("owner", "manager", "trainer")

# One entry per ReportType: which Analytics function backs it, which
# roles may request/view it (identical to the matrix already approved
# and tested for Analytics — not reinvented here), and whether it
# needs trainer self-scoping the way Analytics' own trainers/workouts
# endpoints do.
REPORT_TYPE_CONFIG = {
    GeneratedReport.ReportType.REVENUE: {
        "service": analytics_services.get_revenue_analytics,
        "roles": BUSINESS_ROLES,
        "trainer_scoped": False,
    },
    GeneratedReport.ReportType.MEMBERSHIP_SUMMARY: {
        "service": analytics_services.get_membership_analytics,
        "roles": BUSINESS_ROLES,
        "trainer_scoped": False,
    },
    GeneratedReport.ReportType.ATTENDANCE: {
        "service": analytics_services.get_attendance_analytics,
        "roles": OPERATIONAL_ROLES,
        "trainer_scoped": False,
    },
    GeneratedReport.ReportType.CLASSES: {
        "service": analytics_services.get_class_analytics,
        "roles": OPERATIONAL_ROLES,
        "trainer_scoped": False,
    },
    GeneratedReport.ReportType.BOOKINGS: {
        "service": analytics_services.get_booking_analytics,
        "roles": OPERATIONAL_ROLES,
        "trainer_scoped": False,
    },
    GeneratedReport.ReportType.TRAINERS: {
        "service": analytics_services.get_trainer_analytics,
        "roles": TRAINER_SCOPED_ROLES,
        "trainer_scoped": True,
    },
    GeneratedReport.ReportType.WORKOUTS: {
        "service": analytics_services.get_workout_analytics,
        "roles": TRAINER_SCOPED_ROLES,
        "trainer_scoped": True,
    },
}


def resolve_report_period(report: GeneratedReport) -> "analytics_services.Period":
    """
    Builds an Analytics Period from the report's own period_start/
    period_end fields (both-or-neither, already DB- and clean()-
    enforced on the model). Defaults to last_30_days when neither is
    set — the model explicitly allows this for "report types that
    aren't period-bound," and defaulting rather than erroring matches
    Analytics' own resolve_period() behavior for a missing period.
    """
    if report.period_start and report.period_end:
        return analytics_services.Period(start=report.period_start, end=report.period_end, label="custom")
    today = timezone.localdate()
    return analytics_services.Period(start=today - timedelta(days=29), end=today, label="last_30_days")


def generate_report(report: GeneratedReport, trainer: Trainer | None = None) -> GeneratedReport:
    """
    Drives the report through its full documented lifecycle
    (pending -> generating -> completed/failed), calling the correct
    Analytics function, and persisting the result as an immutable JSON
    snapshot in `file`.

    `trainer` is resolved by the caller (views.py) exactly the way
    Analytics' own self-scoping views resolve it — None for a
    staff-initiated (gym-wide) report, a specific Trainer instance for
    a trainer's own self-scoped report. Ignored entirely for report
    types where config["trainer_scoped"] is False.

    Runs synchronously for this milestone (approved architecture
    decision) — the status transitions happen in sequence within this
    one call rather than across a Celery task boundary, but the
    lifecycle itself is identical either way, which is exactly what
    makes swapping in real async execution later a service-layer
    change, not an API-shape change.

    Any exception during generation is caught and recorded as a
    first-class `failed` state (with `error_message`) rather than
    propagating as a 500 — the model was explicitly designed to
    represent generation failure as valid data, not an application
    error.
    """
    report.status = GeneratedReport.Status.GENERATING
    report.save(update_fields=["status", "updated_at"])

    try:
        config = REPORT_TYPE_CONFIG[report.report_type]
        period = resolve_report_period(report)

        if config["trainer_scoped"]:
            data = config["service"](report.gym, period, trainer=trainer)
        else:
            data = config["service"](report.gym, period)

        payload = json.dumps(
            {"report_type": report.report_type, "period": analytics_services.serialize_period(period), "data": data},
            cls=DjangoJSONEncoder,
        )
        report.file.save(f"{report.id}.json", ContentFile(payload.encode("utf-8")), save=False)
        report.status = GeneratedReport.Status.COMPLETED
        report.completed_at = timezone.now()
        report.error_message = ""
    except Exception as exc:  # noqa: BLE001 - deliberately broad; any failure becomes a recorded, visible `failed` state
        report.status = GeneratedReport.Status.FAILED
        report.error_message = str(exc)[:2000]

    report.save()
    return report


def read_report_snapshot(report: GeneratedReport) -> dict | None:
    """
    Reads back the JSON snapshot for a completed report. Returns None
    for any non-completed status (matching the model's own documented
    states — there is nothing meaningful to read while pending/
    generating/failed).
    """
    if report.status != GeneratedReport.Status.COMPLETED or not report.file:
        return None
    report.file.open("r")
    try:
        return json.loads(report.file.read())
    finally:
        report.file.close()
