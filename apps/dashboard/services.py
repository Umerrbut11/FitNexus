"""
Services layer for the Dashboard API.

This module contains ZERO new calculations. Every number comes from
apps.analytics.services (including the two new
get_expiring_memberships()/get_pending_payments() helpers added
alongside it for this milestone); every list of "my own records" is
the same simple ownership filter (`.filter(user=request.user)` /
`.filter(recipient=request.user)`) already used identically in
MembershipViewSet, BookingViewSet, and NotificationViewSet — reused
here directly, not reimplemented.

Three functions, one per approved dashboard type:
  get_business_dashboard() — Owner + Manager (identical existing
    visibility, confirmed during Phase 1 inspection — one dashboard,
    not two).
  get_trainer_dashboard()  — self-scoped via the same `trainer`
    parameter Analytics' own trainer/workout functions already accept.
  get_member_dashboard()   — not Analytics-derived at all; Analytics
    has zero Member-role access (confirmed during inspection), so this
    composes already-self-scoped resources directly instead.
"""

from django.utils import timezone

from apps.analytics import services as analytics_services
from apps.bookings.models import Booking
from apps.classes.models import ClassSession
from apps.memberships.models import Membership
from apps.notifications.models import Notification

# How many upcoming bookings / recent notifications a Member dashboard
# card reasonably shows at once — a dashboard card, not a paginated
# list view, so a small fixed cap rather than pagination.
MEMBER_DASHBOARD_LIST_LIMIT = 10
MEMBER_DASHBOARD_NOTIFICATION_LIMIT = 5


def get_business_dashboard(gym, period: analytics_services.Period) -> dict:
    """
    Owner/Manager dashboard: every Analytics domain function, plus the
    two new forward-looking helpers, plus today's sessions (reusing
    the same ClassSession query shape CalendarView already
    established — no new query pattern invented).
    """
    today = timezone.localdate()
    todays_sessions = (
        ClassSession.objects.for_tenant(gym).filter(date=today).select_related("class_type").order_by("start_time")
    )

    return {
        "membership": analytics_services.get_membership_analytics(gym, period),
        "revenue": analytics_services.get_revenue_analytics(gym, period),
        "attendance": analytics_services.get_attendance_analytics(gym, period),
        "classes": analytics_services.get_class_analytics(gym, period),
        "bookings": analytics_services.get_booking_analytics(gym, period),
        "trainers": analytics_services.get_trainer_analytics(gym, period),
        "workouts": analytics_services.get_workout_analytics(gym, period),
        "expiring_memberships": analytics_services.get_expiring_memberships(gym),
        "pending_payments": analytics_services.get_pending_payments(gym),
        "todays_sessions": todays_sessions,
    }


def get_trainer_dashboard(gym, period: analytics_services.Period, trainer) -> dict:
    """
    Trainer dashboard: the same self-scoping Analytics' own
    get_trainer_analytics()/get_workout_analytics() already support
    via their `trainer` parameter — `trainer` is required (non-None)
    here, unlike the business dashboard's staff-wide call, since a
    Trainer dashboard by definition shows only the requester's own
    data.
    """
    today = timezone.localdate()
    todays_sessions = (
        ClassSession.objects.for_tenant(gym)
        .filter(date=today, instructor_id=trainer.user_id)
        .select_related("class_type")
        .order_by("start_time")
    )

    return {
        "trainer": analytics_services.get_trainer_analytics(gym, period, trainer=trainer),
        "workouts": analytics_services.get_workout_analytics(gym, period, trainer=trainer),
        "todays_sessions": todays_sessions,
    }


def get_member_dashboard(gym, user) -> dict:
    """
    Member dashboard: composes already-self-scoped querysets exactly
    as MembershipViewSet/BookingViewSet/NotificationViewSet already
    filter them for a Member — no new ownership logic, no Analytics
    involvement (Analytics has no Member-role access at all, confirmed
    during Phase 1 inspection).
    """
    membership = (
        Membership.objects.for_tenant(gym)
        .filter(user=user, status=Membership.Status.ACTIVE)
        .select_related("plan")
        .order_by("-end_date")
        .first()
    )

    upcoming_bookings = (
        Booking.objects.for_tenant(gym)
        .filter(user=user, status=Booking.Status.CONFIRMED)
        .select_related("session", "session__class_type")
        .order_by("session__date", "session__start_time")[:MEMBER_DASHBOARD_LIST_LIMIT]
    )

    unread_notification_count = Notification.objects.for_tenant(gym).filter(recipient=user, is_read=False).count()

    recent_notifications = (
        Notification.objects.for_tenant(gym)
        .filter(recipient=user)
        .order_by("-created_at")[:MEMBER_DASHBOARD_NOTIFICATION_LIMIT]
    )

    return {
        "membership": membership,
        "upcoming_bookings": upcoming_bookings,
        "unread_notification_count": unread_notification_count,
        "recent_notifications": recent_notifications,
    }
