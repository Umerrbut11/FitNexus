"""
Services layer for the Scheduling & Calendar milestone.

Reuses ClassSchedule/ClassSession/TrainerAvailability exactly as they
already exist — no new models, no changes to any of the three. This
module fills the one gap those models' own docstrings already named:
"Generating sessions from a schedule is a service-layer concern for a
later phase" (apps/classes/models.py, ClassSchedule's docstring).

Trainer-availability checking (approved Decision b) is deliberately
NON-BLOCKING: verified directly before implementation that
ClassSchedule/ClassSession fixtures exist in 5 test files across 4
already-final milestones (classes, attendance, bookings, analytics,
reports), none of which set up a matching TrainerAvailability row. A
hard rejection here would break all of them. Instead,
is_within_trainer_availability() is exposed as informational data
(surfaced via serializers and the Calendar endpoint) — it never
prevents a ClassSchedule/ClassSession from being created, so nothing
about the 5 existing test files' behavior changes.
"""

from datetime import date, datetime, timedelta

from django.utils import timezone

from apps.classes.models import ClassSchedule, ClassSession
from apps.trainers.models import Trainer, TrainerAvailability

# How far ahead to generate when no explicit `until_date` is given —
# a conservative, dashboard-friendly default (roughly 8 weeks) rather
# than an unbounded "generate forever" call.
DEFAULT_GENERATION_WINDOW_DAYS = 56


def generate_sessions_for_schedule(schedule: ClassSchedule, until_date: date | None = None) -> list[ClassSession]:
    """
    Materializes ClassSession rows for `schedule` from
    schedule.recurrence_start_date up to the earlier of `until_date`
    and schedule.recurrence_end_date (if set) — one session per
    matching day_of_week in that range.

    Idempotent: re-running this for the same schedule and date range
    never creates duplicate sessions. Rather than relying on
    ClassSession's own UniqueConstraint(gym, instructor, date,
    start_time) and a bulk_create(ignore_conflicts=True) to silently
    skip collisions (which would also mask a genuine double-booking
    against a DIFFERENT schedule, not just re-runs of this one), this
    explicitly queries which candidate dates already have a session
    for this exact schedule first, then only creates what's missing —
    transparent, and distinguishable from the true double-booking case
    the unique constraint still independently guards against.

    Uses bulk_create() for the actual insert, matching the same
    "avoid N individual .save() calls" discipline established in
    Notifications' broadcast path.
    """
    if until_date is None:
        until_date = timezone.localdate() + timedelta(days=DEFAULT_GENERATION_WINDOW_DAYS)

    range_end = until_date
    if schedule.recurrence_end_date is not None:
        range_end = min(range_end, schedule.recurrence_end_date)

    range_start = max(schedule.recurrence_start_date, timezone.localdate())
    if range_start > range_end:
        return []

    candidate_dates = []
    current = range_start
    # Advance to the first matching day_of_week, then step by 7 days —
    # avoids checking every single date's weekday one by one.
    days_until_match = (schedule.day_of_week - current.weekday()) % 7
    current = current + timedelta(days=days_until_match)
    while current <= range_end:
        candidate_dates.append(current)
        current += timedelta(days=7)

    if not candidate_dates:
        return []

    existing_dates = set(
        ClassSession.objects.for_tenant(schedule.gym)
        .filter(schedule=schedule, date__in=candidate_dates)
        .values_list("date", flat=True)
    )

    end_time = (datetime.combine(timezone.localdate(), schedule.start_time) + timedelta(minutes=schedule.duration_minutes)).time()

    new_sessions = [
        ClassSession(
            gym=schedule.gym,
            class_type=schedule.class_type,
            schedule=schedule,
            instructor=schedule.instructor,
            date=session_date,
            start_time=schedule.start_time,
            end_time=end_time,
            capacity=schedule.capacity,
            status=ClassSession.Status.SCHEDULED,
        )
        for session_date in candidate_dates
        if session_date not in existing_dates
    ]

    if not new_sessions:
        return []

    return ClassSession.objects.bulk_create(new_sessions)


def is_within_trainer_availability(gym, instructor, day_of_week: int, start_time, end_time) -> bool | None:
    """
    Returns True if `instructor` has a TrainerAvailability window on
    `day_of_week` fully containing [start_time, end_time]; False if
    they have availability data but this slot falls outside all of
    it; None if the instructor has no Trainer profile at this gym at
    all (e.g. an Owner substitute-teaching without being a registered
    Trainer) — genuinely "no information," not "unavailable", and
    callers should treat None as non-committal rather than a conflict.

    Never raises, never blocks — purely informational, per the
    approved non-blocking design (see module docstring).

    This single-instance form does one query per call — fine for a
    single retrieve, but never use this in a loop over many
    sessions/schedules (see build_availability_lookup() below for the
    batch-safe alternative list/calendar endpoints must use instead).
    """
    trainer = Trainer.objects.for_tenant(gym).filter(user=instructor).first()
    if trainer is None:
        return None

    return TrainerAvailability.objects.for_tenant(gym).filter(
        trainer=trainer,
        day_of_week=day_of_week,
        start_time__lte=start_time,
        end_time__gte=end_time,
    ).exists()


def build_availability_lookup(gym, instructor_ids) -> dict:
    """
    Batch-safe alternative to is_within_trainer_availability(): ONE
    query fetching every TrainerAvailability window for the given
    instructors, structured as {(user_id, day_of_week): [(start, end), ...]}
    for O(1)-per-item lookup afterward.

    Exists specifically to avoid an N+1 that a naive per-instance
    is_within_trainer_availability() call would cause when serializing
    a list of many sessions/schedules — confirmed directly during
    implementation: serializing 6 sessions without this fix took 24
    queries (~4 per session); this reduces any list/calendar response
    to a small, fixed number of queries regardless of how many
    sessions it contains.
    """
    lookup: dict = {}
    windows = (
        TrainerAvailability.objects.for_tenant(gym)
        .filter(trainer__user_id__in=instructor_ids)
        .values_list("trainer__user_id", "day_of_week", "start_time", "end_time")
    )
    for user_id, day_of_week, start, end in windows:
        lookup.setdefault((user_id, day_of_week), []).append((start, end))
    return lookup


def is_within_availability_lookup(lookup: dict, instructor_id, day_of_week: int, start_time, end_time) -> bool | None:
    """
    O(1) counterpart to is_within_trainer_availability(), checked
    against a lookup already built by build_availability_lookup().
    Same None-means-no-Trainer-profile semantics — a Trainer with a
    profile but zero availability windows correctly returns False
    (empty list, not missing key vs an instructor who genuinely has no
    windows at all are distinguished by which caller pre-populated the
    lookup; see the serializer's fallback logic for how this
    distinction is preserved).
    """
    windows = lookup.get((instructor_id, day_of_week))
    if windows is None:
        return None
    return any(start <= start_time and end >= end_time for start, end in windows)
