from datetime import date, timedelta

from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole
from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.classes.serializers import ClassScheduleSerializer, ClassSessionSerializer, ClassTypeSerializer
from apps.classes.services import build_availability_lookup, generate_sessions_for_schedule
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

        created = generate_sessions_for_schedule(schedule, until_date=until_date)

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


class ClassSessionViewSet(AvailabilityLookupContextMixin, TenantScopedModelViewSet):
    queryset = ClassSession.objects.select_related("class_type", "instructor")
    serializer_class = ClassSessionSerializer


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
