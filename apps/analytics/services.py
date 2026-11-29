"""
Services layer for the Analytics API.

This is the one new architectural pattern introduced in this milestone
(approved explicitly — see the Phase 1 architecture decision): every
other app in this project puts its queryset/business logic directly
in views.py. Analytics is different because its consumers are
explicitly NOT limited to this app's own views — the approved roadmap
names Reports, Scheduled Reports, Notifications, Executive Dashboards,
and AI Insights as future modules that need the exact same aggregation
logic. Putting it here, importable independently of any view, is what
makes that reuse possible without duplicating queries or routing
Reports' logic through analytics.views (which would be backwards —
views are not library code).

Every function here takes a `gym` (never trusts a client-provided
tenant id) and a `Period` (see resolve_period()) and returns a plain
dict shaped for direct JSON serialization — no model instances, no
QuerySets escape this module.

Design note on time filtering: two genuinely different kinds of
metric exist here, and conflating them would be a data-modeling
mistake, not just a naming one:
  - SNAPSHOT metrics (e.g. active_members, expired_memberships,
    estimated_mrr) describe the CURRENT state as of `period.end`,
    independent of how much history the period window covers.
  - FLOW metrics (e.g. new_members, revenue, bookings created) count
    events that occurred WITHIN [period.start, period.end].
Each function's docstring says which kind it computes.
"""

from collections import namedtuple
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Case, Count, DecimalField, ExpressionWrapper, F, IntegerField, OuterRef, Q, Subquery, Sum, When
from django.db.models.functions import Coalesce, ExtractHour, TruncDate, TruncMonth
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.attendance.models import CheckIn
from apps.core.display import display_name
from apps.bookings.models import Booking
from apps.classes.models import ClassSession
from apps.memberships.models import Membership, MembershipPlan, Payment, Transaction
from apps.trainers.models import Trainer
from apps.workouts.models import WorkoutPlan, WorkoutPlanExercise

Period = namedtuple("Period", ["start", "end", "label"])

VALID_PERIOD_LABELS = {
    "today",
    "last_7_days",
    "last_30_days",
    "this_month",
    "last_month",
    "this_year",
    "custom",
}

# Monthly-equivalent divisor per billing interval, for estimated MRR.
# one_time plans are excluded entirely (never recurring revenue).
_MRR_INTERVAL_DIVISOR = {
    MembershipPlan.BillingInterval.MONTHLY: 1,
    MembershipPlan.BillingInterval.QUARTERLY: 3,
    MembershipPlan.BillingInterval.SEMI_ANNUAL: 6,
    MembershipPlan.BillingInterval.ANNUAL: 12,
}


def _gym_tz(gym):
    try:
        return ZoneInfo(gym.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _display_names(user_ids) -> dict:
    """One query: {user_id: "First Last" (or email)} for the charts' labels."""
    ids = {i for i in user_ids if i is not None}
    if not ids:
        return {}
    return {u.id: display_name(u) for u in User.objects.filter(id__in=ids).only("id", "first_name", "last_name", "email")}


def resolve_period(request) -> Period:
    """
    Parses the `period` query param (one consistent filtering strategy
    used by every Analytics endpoint), or `start_date`/`end_date` for
    a custom range. Raises a DRF ValidationError (clean 400) on
    anything malformed — this is the single place that validation
    logic lives, so every domain endpoint gets identical, predictable
    error behavior for free.
    """
    today = timezone.localdate()
    label = request.query_params.get("period")
    start_param = request.query_params.get("start_date")
    end_param = request.query_params.get("end_date")

    if start_param or end_param:
        if not (start_param and end_param):
            raise ValidationError(
                {"date_range": "Both start_date and end_date are required together."}
            )
        try:
            start = date.fromisoformat(start_param)
            end = date.fromisoformat(end_param)
        except ValueError:
            raise ValidationError({"date_range": "start_date/end_date must be in YYYY-MM-DD format."})
        if end < start:
            raise ValidationError({"date_range": "end_date must not be before start_date."})
        return Period(start=start, end=end, label="custom")

    label = label or "last_30_days"
    if label not in VALID_PERIOD_LABELS or label == "custom":
        raise ValidationError(
            {
                "period": (
                    f"Invalid period '{label}'. Must be one of: "
                    f"{', '.join(sorted(VALID_PERIOD_LABELS - {'custom'}))}, "
                    "or provide start_date/end_date."
                )
            }
        )

    if label == "today":
        return Period(start=today, end=today, label=label)
    if label == "last_7_days":
        return Period(start=today - timedelta(days=6), end=today, label=label)
    if label == "last_30_days":
        return Period(start=today - timedelta(days=29), end=today, label=label)
    if label == "this_month":
        return Period(start=today.replace(day=1), end=today, label=label)
    if label == "last_month":
        first_of_this_month = today.replace(day=1)
        last_of_last_month = first_of_this_month - timedelta(days=1)
        return Period(start=last_of_last_month.replace(day=1), end=last_of_last_month, label=label)
    if label == "this_year":
        return Period(start=today.replace(month=1, day=1), end=today, label=label)


def period_to_datetime_range(period: Period):
    """
    Converts a date-based Period into a timezone-aware [start, end]
    datetime range for filtering DateTimeField columns
    (CheckIn.checked_in_at, Transaction.processed_at, Booking.booked_at)
    — end is inclusive of the whole final day, not midnight.
    """
    start_dt = timezone.make_aware(datetime.combine(period.start, time.min))
    end_dt = timezone.make_aware(datetime.combine(period.end, time.max))
    return start_dt, end_dt


def serialize_period(period: Period) -> dict:
    return {"label": period.label, "start_date": period.start.isoformat(), "end_date": period.end.isoformat()}


def _confirmed_bookings_per_session():
    """
    Returns a Subquery expression computing, for each ClassSession,
    its count of confirmed-or-attended bookings — as a genuine
    per-row scalar, NOT a join-based annotation.

    This exists specifically to avoid a real fan-out bug: annotating
    `Count("bookings", filter=...)` alongside `Sum("capacity")` in the
    SAME grouped (`.values().annotate()`) query causes Django to JOIN
    to the bookings table before grouping — which multiplies each
    session row once per matching booking, silently inflating
    `Sum("capacity")` by however many bookings that session has. A
    correlated Subquery sidesteps this entirely: it's evaluated once
    per outer row before any grouping/join happens, so it behaves
    exactly like a plain field and is safe to Sum() when later grouped
    by class_type or instructor. Shared here because this exact
    combination (utilization = bookings / capacity, grouped) is needed
    by both get_class_analytics() and get_trainer_analytics().
    """
    return Coalesce(
        Subquery(
            Booking.objects.filter(
                session=OuterRef("pk"), status__in=[Booking.Status.CONFIRMED, Booking.Status.ATTENDED]
            )
            .order_by()
            .values("session")
            .annotate(count=Count("id"))
            .values("count"),
            output_field=IntegerField(),
        ),
        0,
    )


# ---------------------------------------------------------------------------
# Membership analytics (Owner/Manager only — business KPIs)
# ---------------------------------------------------------------------------


def get_membership_analytics(gym, period: Period) -> dict:
    memberships = Membership.objects.for_tenant(gym)
    as_of = period.end

    # SNAPSHOT: current state as of period.end, not bounded by period.start.
    active_members = memberships.filter(status=Membership.Status.ACTIVE, end_date__gte=as_of).values("user").distinct().count()
    # Includes memberships explicitly marked expired AND active-status
    # memberships whose end_date has already passed but haven't been
    # transitioned yet — there's no scheduled job reconciling `status`
    # against `end_date` in this codebase today (see module docstring
    # on this file's counterpart in bookings/attendance for the same
    # class of gap), so trusting `status` alone would under-report.
    expired_memberships = memberships.filter(
        Q(status=Membership.Status.EXPIRED) | Q(status=Membership.Status.ACTIVE, end_date__lt=as_of)
    ).count()

    # FLOW: bounded by [period.start, period.end].
    period_memberships = memberships.filter(start_date__range=[period.start, period.end])
    returning_user_ids = memberships.filter(start_date__lt=period.start).values("user_id")
    new_members = period_memberships.exclude(user_id__in=returning_user_ids).values("user_id").distinct().count()
    renewals = period_memberships.filter(user_id__in=returning_user_ids).count()
    churned = memberships.filter(
        status__in=[Membership.Status.CANCELLED, Membership.Status.EXPIRED],
        end_date__range=[period.start, period.end],
    ).count()

    plan_distribution = list(
        memberships.filter(status=Membership.Status.ACTIVE, end_date__gte=as_of)
        .values(plan_name=F("plan__name"))
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    return {
        "active_members": active_members,
        "expired_memberships": expired_memberships,
        "new_members": new_members,
        "renewals": renewals,
        "churned_memberships": churned,
        "membership_growth": new_members - churned,
        "plan_distribution": plan_distribution,
    }


def get_expiring_memberships(gym, days_ahead: int = 7) -> list[dict]:
    """
    List-shaped, forward-looking companion to get_membership_analytics'
    (backward-looking) expired_memberships count — genuinely new logic,
    not duplicated from anywhere: nothing else in this codebase
    computes "expiring soon" (confirmed during the Dashboard milestone's
    Phase 1 inspection). Added here, not in a dashboard-specific
    module, to keep membership-domain business logic in exactly one
    place, matching every other Analytics function's placement
    rationale.

    Returns active memberships whose end_date falls within
    [today, today + days_ahead] — a SNAPSHOT view (not period-bound),
    same category as active_members/estimated_mrr in
    get_membership_analytics.
    """
    today = timezone.localdate()
    cutoff = today + timedelta(days=days_ahead)

    memberships = (
        Membership.objects.for_tenant(gym)
        .filter(status=Membership.Status.ACTIVE, end_date__gte=today, end_date__lte=cutoff)
        .select_related("user", "plan")
        .order_by("end_date")
    )

    return [
        {
            "membership_id": str(m.id),
            "user_id": m.user_id,
            "user_name": display_name(m.user),
            "plan_name": m.plan.name,
            "end_date": m.end_date,
            "days_remaining": (m.end_date - today).days,
        }
        for m in memberships
    ]


# ---------------------------------------------------------------------------
# Revenue analytics (Owner/Manager only)
# ---------------------------------------------------------------------------


def get_revenue_analytics(gym, period: Period) -> dict:
    start_dt, end_dt = period_to_datetime_range(period)
    transactions = Transaction.objects.for_tenant(gym).filter(
        status=Transaction.Status.COMPLETED, processed_at__range=[start_dt, end_dt]
    )

    charges = transactions.filter(transaction_type=Transaction.TransactionType.CHARGE).aggregate(total=Sum("amount"))["total"] or 0
    refunds = transactions.filter(transaction_type=Transaction.TransactionType.REFUND).aggregate(total=Sum("amount"))["total"] or 0
    total_revenue = charges - refunds

    now = timezone.localdate()
    month_start_dt = timezone.make_aware(datetime.combine(now.replace(day=1), time.min))
    month_end_dt = timezone.make_aware(datetime.combine(now, time.max))
    month_transactions = Transaction.objects.for_tenant(gym).filter(
        status=Transaction.Status.COMPLETED, processed_at__range=[month_start_dt, month_end_dt]
    )
    month_charges = month_transactions.filter(transaction_type=Transaction.TransactionType.CHARGE).aggregate(total=Sum("amount"))["total"] or 0
    month_refunds = month_transactions.filter(transaction_type=Transaction.TransactionType.REFUND).aggregate(total=Sum("amount"))["total"] or 0

    # Chart-ready trend: daily buckets for windows up to ~31 days,
    # monthly buckets for anything longer, so a year-long trend doesn't
    # return 365 points a chart component would need to re-bucket
    # client-side — the frontend should never have to do that math.
    span_days = (period.end - period.start).days
    trunc_fn = TruncDate if span_days <= 31 else TruncMonth
    bucket_field = "day" if span_days <= 31 else "month"
    revenue_trend = list(
        transactions.filter(transaction_type=Transaction.TransactionType.CHARGE)
        .annotate(**{bucket_field: trunc_fn("processed_at")})
        .values(bucket_field)
        .annotate(revenue=Sum("amount"))
        .order_by(bucket_field)
    )

    # Estimated MRR: SNAPSHOT as of today, independent of the selected
    # period — normalizes each currently-active plan's price to a
    # monthly-equivalent via Case/When, entirely DB-side.
    mrr_case = Case(
        *[
            When(plan__billing_interval=interval, then=ExpressionWrapper(F("plan__price") / divisor, output_field=DecimalField(max_digits=12, decimal_places=2)))
            for interval, divisor in _MRR_INTERVAL_DIVISOR.items()
        ],
        default=0,
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    estimated_mrr = (
        Membership.objects.for_tenant(gym)
        .filter(status=Membership.Status.ACTIVE, end_date__gte=now)
        .annotate(monthly_equivalent=mrr_case)
        .aggregate(total=Sum("monthly_equivalent"))["total"]
        or 0
    )

    revenue_by_plan = list(
        transactions.filter(transaction_type=Transaction.TransactionType.CHARGE)
        .values(plan_name=F("payment__membership__plan__name"))
        .annotate(revenue=Sum("amount"))
        .order_by("-revenue")
    )

    return {
        "total_revenue": total_revenue,
        "monthly_revenue": month_charges - month_refunds,
        "estimated_mrr": estimated_mrr,
        "revenue_trend": revenue_trend,
        "revenue_by_plan": revenue_by_plan,
    }


def get_pending_payments(gym) -> list[dict]:
    """
    List-shaped companion to get_revenue_analytics: Payment.status/
    due_date already exist (Payments milestone) but nothing anywhere
    in this codebase queries "which payments are still outstanding"
    (confirmed during the Dashboard milestone's Phase 1 inspection).
    Genuinely new logic, placed here for the same reason
    get_expiring_memberships sits beside get_membership_analytics.

    A SNAPSHOT view (not period-bound) — outstanding payments are a
    current-state concern, not a flow bounded by an arbitrary date
    range, same reasoning as active_members/estimated_mrr.
    """
    today = timezone.localdate()

    payments = (
        Payment.objects.for_tenant(gym)
        .filter(status__in=[Payment.Status.PENDING, Payment.Status.PARTIALLY_PAID])
        .select_related("membership", "membership__user")
        .order_by("due_date")
    )

    return [
        {
            "payment_id": str(p.id),
            "user_id": p.membership.user_id,
            "user_name": display_name(p.membership.user),
            "amount_due": p.amount_due,
            "currency": p.currency,
            "status": p.status,
            "due_date": p.due_date,
            "is_overdue": p.due_date < today,
        }
        for p in payments
    ]


# ---------------------------------------------------------------------------
# Attendance analytics (Owner/Manager/Front Desk) — CheckIn is the
# authoritative source; see the module docstring and the approved
# architecture decision for why Booking.status is deliberately NOT
# used here.
# ---------------------------------------------------------------------------


def get_attendance_analytics(gym, period: Period) -> dict:
    start_dt, end_dt = period_to_datetime_range(period)
    check_ins = CheckIn.objects.for_tenant(gym).filter(checked_in_at__range=[start_dt, end_dt])

    daily_attendance = list(
        check_ins.annotate(day=TruncDate("checked_in_at")).values("day").annotate(count=Count("id")).order_by("day")
    )

    # Hours in the gym's own time zone (not the server's UTC), so 7 am in Multan shows as 7, not 2.
    peak_hours = list(
        check_ins.annotate(hour=ExtractHour("checked_in_at", tzinfo=_gym_tz(gym)))
        .values("hour")
        .annotate(count=Count("id"))
        .order_by("-count")[:5]
    )

    most_active_members = list(
        check_ins.values("user_id")
        .annotate(check_in_count=Count("id"))
        .order_by("-check_in_count")[:10]
    )
    names = _display_names(row["user_id"] for row in most_active_members)
    for row in most_active_members:
        row["user_name"] = names.get(row["user_id"], "")

    total_check_ins = check_ins.count()
    distinct_attendees = check_ins.values("user_id").distinct().count()
    active_member_ids = (
        Membership.objects.for_tenant(gym)
        .filter(status=Membership.Status.ACTIVE, end_date__gte=period.end)
        .values("user")
        .distinct()
    )
    active_members = active_member_ids.count()
    # Share of ACTIVE members who visited at least once in the period. Fixed
    # 2026-11-28: it used to divide everyone who checked in (including people
    # whose membership has since ended) by the active members, giving >100%.
    active_attendees = check_ins.filter(user_id__in=active_member_ids).values("user_id").distinct().count()
    attendance_rate = round((active_attendees / active_members) * 100, 2) if active_members else 0

    return {
        "total_check_ins": total_check_ins,
        "distinct_attendees": distinct_attendees,
        "attendance_rate_percent": attendance_rate,
        "daily_attendance": daily_attendance,
        "peak_attendance_hours": peak_hours,
        "most_active_members": most_active_members,
    }


# ---------------------------------------------------------------------------
# Classes analytics (Owner/Manager/Front Desk)
# ---------------------------------------------------------------------------


def get_class_analytics(gym, period: Period) -> dict:
    sessions = ClassSession.objects.for_tenant(gym).filter(date__range=[period.start, period.end])

    # confirmed_bookings is a per-session scalar (Subquery, not a join)
    # — see _confirmed_bookings_per_session()'s docstring for why this
    # matters: combining a join-based Count with Sum("capacity") in the
    # same grouped query silently inflates capacity by the number of
    # matching bookings per session.
    sessions_with_bookings = sessions.annotate(confirmed_bookings=_confirmed_bookings_per_session())

    utilization_agg = sessions_with_bookings.aggregate(
        total_bookings=Sum("confirmed_bookings"), total_capacity=Sum("capacity")
    )
    total_bookings = utilization_agg["total_bookings"] or 0
    total_capacity = utilization_agg["total_capacity"] or 0
    avg_utilization = round((total_bookings / total_capacity) * 100, 2) if total_capacity else 0

    by_class_type = list(
        sessions_with_bookings.values(class_type_name=F("class_type__name"))
        .annotate(total_bookings=Sum("confirmed_bookings"), total_capacity=Sum("capacity"))
        .annotate(
            utilization_percent=Case(
                When(total_capacity__gt=0, then=ExpressionWrapper(F("total_bookings") * 100.0 / F("total_capacity"), output_field=DecimalField(max_digits=6, decimal_places=2))),
                default=0,
                output_field=DecimalField(max_digits=6, decimal_places=2),
            )
        )
        .order_by("-total_bookings")
    )

    cancelled_sessions = sessions.filter(status=ClassSession.Status.CANCELLED).count()

    return {
        "average_utilization_percent": avg_utilization,
        "cancelled_sessions": cancelled_sessions,
        "most_popular_classes": by_class_type[:5],
        "least_popular_classes": sorted(by_class_type, key=lambda row: row["total_bookings"] or 0)[:5],
    }


# ---------------------------------------------------------------------------
# Trainer analytics (Owner/Manager: all trainers. Trainer: self only —
# `trainer` param is None for staff, a specific Trainer instance for a
# self-scoped trainer request; the caller (view) resolves which.)
# ---------------------------------------------------------------------------


def get_trainer_analytics(gym, period: Period, trainer: Trainer | None = None) -> dict:
    sessions = ClassSession.objects.for_tenant(gym).filter(date__range=[period.start, period.end])
    if trainer is not None:
        sessions = sessions.filter(instructor_id=trainer.user_id)

    # Same fan-out hazard as get_class_analytics: annotating a
    # join-based Count("bookings", ...) here — alongside
    # Count("id", ...) and Sum("capacity") in the same grouped query —
    # would inflate ALL THREE by however many bookings each session
    # has, not just the capacity sum. Using the per-session subquery
    # first removes the join to bookings from the grouped query
    # entirely, so grouping by instructor afterward is safe.
    sessions = sessions.annotate(confirmed_bookings=_confirmed_bookings_per_session())

    per_trainer = list(
        sessions.values(trainer_user_id=F("instructor_id"))
        .annotate(
            sessions_conducted=Count("id", filter=Q(status=ClassSession.Status.COMPLETED)),
            confirmed_bookings=Sum("confirmed_bookings"),
            total_capacity=Sum("capacity"),
        )
        .annotate(
            utilization_percent=Case(
                When(total_capacity__gt=0, then=ExpressionWrapper(F("confirmed_bookings") * 100.0 / F("total_capacity"), output_field=DecimalField(max_digits=6, decimal_places=2))),
                default=0,
                output_field=DecimalField(max_digits=6, decimal_places=2),
            )
        )
        .order_by("-sessions_conducted")
    )

    start_dt, end_dt = period_to_datetime_range(period)
    names = _display_names(row["trainer_user_id"] for row in per_trainer)
    for row in per_trainer:
        row["trainer_name"] = names.get(row["trainer_user_id"], "")
        row["clients_reached"] = (
            CheckIn.objects.for_tenant(gym)
            .filter(checked_in_at__range=[start_dt, end_dt], booking__session__instructor_id=row["trainer_user_id"])
            .values("user")
            .distinct()
            .count()
        )

    return {"trainers": per_trainer}


# ---------------------------------------------------------------------------
# Bookings analytics (Owner/Manager/Front Desk)
# ---------------------------------------------------------------------------


def get_booking_analytics(gym, period: Period) -> dict:
    bookings = Booking.objects.for_tenant(gym).filter(booked_at__date__range=[period.start, period.end])

    total_bookings = bookings.count()
    cancelled = bookings.filter(status=Booking.Status.CANCELLED).count()
    no_show = bookings.filter(status=Booking.Status.NO_SHOW).count()
    attended = bookings.filter(status=Booking.Status.ATTENDED).count()
    resolved = attended + no_show  # sessions that have actually occurred and been marked either way

    cancellation_rate = round((cancelled / total_bookings) * 100, 2) if total_bookings else 0
    no_show_rate = round((no_show / resolved) * 100, 2) if resolved else 0

    sessions_capacity = (
        ClassSession.objects.for_tenant(gym).filter(date__range=[period.start, period.end]).aggregate(total=Sum("capacity"))["total"] or 0
    )
    confirmed_or_attended = bookings.filter(status__in=[Booking.Status.CONFIRMED, Booking.Status.ATTENDED]).count()
    booking_rate = round((confirmed_or_attended / sessions_capacity) * 100, 2) if sessions_capacity else 0

    booking_trends = list(
        bookings.annotate(day=TruncDate("booked_at")).values("day").annotate(count=Count("id")).order_by("day")
    )

    return {
        "total_bookings": total_bookings,
        "booking_rate_percent": booking_rate,
        "cancellation_rate_percent": cancellation_rate,
        "no_show_rate_percent": no_show_rate,
        "booking_trends": booking_trends,
    }


# ---------------------------------------------------------------------------
# Workouts analytics (Owner/Manager: full. Trainer: own plans only —
# same `trainer` parameter convention as get_trainer_analytics.)
# ---------------------------------------------------------------------------


def get_workout_analytics(gym, period: Period, trainer: Trainer | None = None) -> dict:
    plans = WorkoutPlan.objects.for_tenant(gym).filter(created_at__date__range=[period.start, period.end])
    if trainer is not None:
        plans = plans.filter(created_by=trainer)

    plan_ids = plans.values_list("id", flat=True)
    entries = WorkoutPlanExercise.objects.for_tenant(gym).filter(workout_plan_id__in=plan_ids)

    exercise_popularity = list(
        entries.values(exercise_name=F("exercise__name")).annotate(times_used=Count("id")).order_by("-times_used")[:10]
    )
    muscle_group_totals = list(
        entries.values(muscle_group=F("exercise__muscle_group")).annotate(times_used=Count("id")).order_by("-times_used")
    )

    result = {
        "workout_plans_created": plans.count(),
        "exercise_popularity": exercise_popularity,
        "most_trained_muscle_groups": muscle_group_totals,
    }

    if trainer is None:
        by_trainer = list(
            plans.values("created_by__user_id").annotate(count=Count("id")).order_by("-count")
        )
        names = _display_names(row["created_by__user_id"] for row in by_trainer)
        result["plans_by_trainer"] = [
            {"trainer_name": names.get(row["created_by__user_id"], ""), "count": row["count"]} for row in by_trainer
        ]

    return result
