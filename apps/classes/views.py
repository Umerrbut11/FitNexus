from datetime import date, timedelta

from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole
from apps.bookings.models import Booking
from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.classes.serializers import ClassScheduleSerializer, ClassSessionSerializer, ClassTypeSerializer
from apps.classes.services import build_availability_lookup, generate_sessions_for_schedule
from apps.core.display import display_name
from apps.core.permissions import IsTenantScoped

# A calendar view is meant for a bounded window (a month, a few weeks)
# — capping the requestable range prevents an unbounded, unpaginated
# response (e.g. a 10-year range) from becoming a real performance
# problem, without needing pagination for the normal, expected case.
MAX_CALENDAR_RANGE_DAYS = 180
DEFAULT_CALENDAR_WINDOW_DAYS = 30


class TenantScopedModelViewSet(viewsets.ModelViewSet):
    permission_classes = [
        permissions.IsAuthenticated,
        IsTenantScoped,
        HasGymRole("owner", "manager", "trainer", "front_desk"),
    ]

    def get_queryset(self):
        return self.queryset.for_tenant(self.request.tenant)

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class AvailabilityLookupContextMixin:
    """
    Builds the trainer-availability batch lookup (see
    apps.classes.services.build_availability_lookup) once per `list`
    request and injects it into serializer context — this is what
    makes ClassScheduleSerializer/ClassSessionSerializer's
    within_trainer_availability field O(1)-per-row instead of issuing
    its own query for every single row.

    Only done for `list` — a single retrieve/create/update already
    costs just 1-2 queries via the serializer's own per-instance
    fallback, so precomputing a lookup there would be pure overhead
    for no benefit.
    """

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.action == "list":
            instructor_ids = self.get_queryset().values_list("instructor_id", flat=True).distinct()
            context["availability_lookup"] = build_availability_lookup(self.request.tenant, list(instructor_ids))
        return context


class ClassTypeViewSet(TenantScopedModelViewSet):
    queryset = ClassType.objects
    serializer_class = ClassTypeSerializer


class ClassScheduleViewSet(AvailabilityLookupContextMixin, TenantScopedModelViewSet):
    queryset = ClassSchedule.objects.select_related("class_type", "instructor")
    serializer_class = ClassScheduleSerializer

    @action(detail=True, methods=["post"], url_path="stop")
    def stop(self, request, pk=None):
        """
        Stop a weekly class: the schedule is switched off, ends today, and its
        future sessions are cancelled (their bookings cancelled and members told).
        Past sessions are kept as history.
        """
        schedule = self.get_object()
        today = timezone.localdate()
        schedule.is_active = False
        if schedule.recurrence_end_date is None or schedule.recurrence_end_date > today:
            schedule.recurrence_end_date = max(today, schedule.recurrence_start_date)
        schedule.save(update_fields=["is_active", "recurrence_end_date", "updated_at"])
        cancelled = 0
        for session in ClassSession.objects.filter(schedule=schedule, date__gt=today, status=ClassSession.Status.SCHEDULED):
            session.status = ClassSession.Status.CANCELLED
            session.save(update_fields=["status", "updated_at"])
            cancel_session_bookings(session, "Weekly class stopped by the gym")
            cancelled += 1
        return Response({"cancelled_sessions": cancelled, "schedule": ClassScheduleSerializer(schedule, context={"request": request}).data})

    @action(detail=True, methods=["post"], url_path="generate-sessions")
    def generate_sessions(self, request, pk=None):
        """
        Materializes ClassSession rows for this schedule via
        apps.classes.services.generate_sessions_for_schedule() —
        idempotent, so calling this repeatedly (e.g. from a future
        Celery Beat job) never creates duplicates. Accepts an optional
        `until_date` (YYYY-MM-DD) in the request body; defaults to the
        service's own DEFAULT_GENERATION_WINDOW_DAYS otherwise.
        """
        schedule = self.get_object()

        until_date = None
        until_date_param = request.data.get("until_date")
        if until_date_param:
            try:
                until_date = date.fromisoformat(until_date_param)
            except (TypeError, ValueError):
                raise ValidationError({"until_date": "Must be in YYYY-MM-DD format."})

        # Optional `location` for all the new sessions (schedules have no location
        # of their own); checked first, then one UPDATE for all of them.
        location = str(request.data.get("location") or "").strip()
        if len(location) > 100:
            raise ValidationError({"location": "At most 100 characters."})
        created = generate_sessions_for_schedule(schedule, until_date=until_date)
        if location and created:
            ClassSession.objects.filter(pk__in=[s.pk for s in created]).update(location=location)
            for session in created:
                session.location = location

        # Built explicitly here rather than relying on
        # AvailabilityLookupContextMixin (which only fires for the
        # `list` action) — a large date-range generation could return
        # many sessions in one response, and this must stay O(1)
        # queries regardless, not fall back to the per-instance path.
        lookup = build_availability_lookup(schedule.gym, [schedule.instructor_id])
        serializer = ClassSessionSerializer(
            created, many=True, context={"availability_lookup": lookup, "request": request}
        )
        return Response({"created_count": len(created), "sessions": serializer.data}, status=201)


def cancel_session_bookings(session, reason: str) -> int:
    """
    Added 2026-11-28: when a class is cancelled, its confirmed bookings are
    cancelled too and each booked member is told (in-app + e-mail). Before,
    bookings stayed "confirmed" and nobody was told.
    """
    from apps.notifications.models import Notification, NotificationDelivery
    from apps.notifications.services import create_notification

    now = timezone.now()
    count = 0
    bookings = Booking.objects.filter(session=session, status=Booking.Status.CONFIRMED).select_related("user")
    for booking in bookings:
        booking.status = Booking.Status.CANCELLED
        booking.cancelled_at = now
        booking.cancellation_reason = reason
        booking.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])
        create_notification(
            session.gym, booking.user, Notification.EventType.CLASS_CANCELLED,
            f"Cancelled: {session.class_type.name} on {session.date:%d %b} at {session.start_time:%H:%M}",
            body=f"Sorry, {session.class_type.name} on {session.date:%A %d %b} at {session.start_time:%H:%M} "
                 f"has been cancelled. Your booking has been cancelled; you can book another class.",
            action_url="/app/bookings/", action_label="Book another class", priority=Notification.Priority.HIGH,
            metadata={"session_id": str(session.id), "booking_id": str(booking.id)},
            channels=(NotificationDelivery.Channel.IN_APP, NotificationDelivery.Channel.EMAIL),
        )
        count += 1
    return count


class ClassSessionViewSet(AvailabilityLookupContextMixin, TenantScopedModelViewSet):
    queryset = ClassSession.objects.select_related("class_type", "instructor")
    serializer_class = ClassSessionSerializer

    def perform_update(self, serializer):
        was = serializer.instance.status
        session = serializer.save()
        if was != ClassSession.Status.CANCELLED and session.status == ClassSession.Status.CANCELLED:
            cancel_session_bookings(session, "Class cancelled by the gym")


class CalendarView(APIView):
    """
    Read-only, aggregating endpoint for a dashboard/calendar view.
    Reuses ClassSessionSerializer directly (same representation the
    existing ClassSessionViewSet already returns, including
    within_trainer_availability) rather than duplicating any
    representation logic — this endpoint's only job is date-range
    aggregation and filtering on top of what already exists.

    Same permission model as ClassScheduleViewSet/ClassSessionViewSet
    (Owner/Manager/Trainer/FrontDesk) — this is staff-facing
    scheduling data, not member-facing, matching the resource it's
    built on top of exactly.
    """

    permission_classes = [
        permissions.IsAuthenticated,
        IsTenantScoped,
        HasGymRole("owner", "manager", "trainer", "front_desk"),
    ]

    def get(self, request):
        gym = request.tenant
        today = timezone.localdate()

        start_date = self._parse_date(request.query_params.get("start_date"), "start_date", default=today)
        end_date = self._parse_date(
            request.query_params.get("end_date"),
            "end_date",
            default=start_date + timedelta(days=DEFAULT_CALENDAR_WINDOW_DAYS),
        )

        if end_date < start_date:
            raise ValidationError({"end_date": "end_date must not be before start_date."})
        if (end_date - start_date).days > MAX_CALENDAR_RANGE_DAYS:
            raise ValidationError(
                {"end_date": f"Date range cannot exceed {MAX_CALENDAR_RANGE_DAYS} days."}
            )

        sessions = ClassSession.objects.for_tenant(gym).filter(date__range=[start_date, end_date])

        instructor_id = request.query_params.get("instructor")
        if instructor_id:
            sessions = sessions.filter(instructor_id=instructor_id)

        class_type_id = request.query_params.get("class_type")
        if class_type_id:
            sessions = sessions.filter(class_type_id=class_type_id)

        status_param = request.query_params.get("status")
        if status_param:
            sessions = sessions.filter(status=status_param)

        sessions = sessions.select_related("class_type", "instructor").order_by("date", "start_time")

        instructor_ids = list(sessions.values_list("instructor_id", flat=True).distinct())
        lookup = build_availability_lookup(gym, instructor_ids)

        serializer = ClassSessionSerializer(
            sessions, many=True, context={"availability_lookup": lookup, "request": request}
        )

        return Response(
            {
                "start_date": start_date,
                "end_date": end_date,
                "session_count": len(serializer.data),
                "sessions": serializer.data,
            }
        )

    @staticmethod
    def _parse_date(value, field_name, default):
        if not value:
            return default
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValidationError({field_name: "Must be in YYYY-MM-DD format."})


UPCOMING_DEFAULT_DAYS = 14
UPCOMING_MAX_DAYS = 30


class UpcomingClassesView(APIView):
    """
    GET /api/v1/classes/upcoming/?days=14 — the timetable members may see, so
    they can book themselves (bookings already allow a member to book for
    themselves; this was the missing read side).

    Deliberately small: only SCHEDULED sessions that have not started yet,
    at the caller's own gym, for at most 30 days. Shows the class name, time,
    instructor's display name, location, capacity, spots left and the
    caller's OWN booking for each session. It never shows notes, user ids or
    anyone else's bookings. Any active role at the gym may call it.
    """

    permission_classes = [
        permissions.IsAuthenticated,
        IsTenantScoped,
        HasGymRole("owner", "manager", "front_desk", "trainer", "member"),
    ]

    def get(self, request):
        try:
            days = int(request.query_params.get("days", UPCOMING_DEFAULT_DAYS))
        except ValueError:
            raise ValidationError({"days": "days must be a whole number."}) from None
        if not 1 <= days <= UPCOMING_MAX_DAYS:
            raise ValidationError({"days": f"days must be between 1 and {UPCOMING_MAX_DAYS}."})

        now = timezone.localtime()
        today = now.date()
        mine = Booking.objects.filter(session=OuterRef("pk"), user=request.user)
        sessions = (
            ClassSession.objects.for_tenant(request.tenant)
            .filter(status=ClassSession.Status.SCHEDULED, date__range=[today, today + timedelta(days=days)])
            .filter(Q(date__gt=today) | Q(start_time__gt=now.time()))
            .select_related("class_type", "instructor")
            .annotate(
                confirmed=Count("bookings", filter=Q(bookings__status=Booking.Status.CONFIRMED)),
                my_booking_id=Subquery(mine.values("id")[:1]),
                my_booking_status=Subquery(mine.values("status")[:1]),
            )
            .order_by("date", "start_time")
        )
        return Response([
            {
                "id": str(s.id),
                "class_name": s.class_type.name,
                "date": s.date,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "instructor_name": display_name(s.instructor),
                "location": s.location,
                "capacity": s.capacity,
                "spots_left": max(0, s.capacity - s.confirmed),
                "my_booking_id": str(s.my_booking_id) if s.my_booking_id else None,
                "my_booking_status": s.my_booking_status,
            }
            for s in sessions
        ])
