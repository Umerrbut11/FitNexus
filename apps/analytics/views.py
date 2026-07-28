"""
Views for the Analytics API.

Every endpoint is a plain read-only APIView, not a ModelViewSet — there
is no CRUD resource here (no create/update/destroy make sense for a
computed metric), so forcing the router/ViewSet pattern used elsewhere
in this project would be the "unnecessary abstraction" the approved
architecture explicitly asks to avoid. Each view's only job is:
resolve the period, resolve identity/scope (staff vs self-scoped
trainer), call the matching services.py function, serialize, return.
All business logic and querying lives in services.py — views contain
no aggregation code themselves.

Permission matrix, per the approved architecture:
  Membership, Revenue        -> Owner/Manager only (business KPIs / financials)
  Attendance, Classes,
  Bookings                    -> Owner/Manager/Front Desk (operational)
  Trainers, Workouts          -> Owner/Manager (all) + Trainer (self only)
  Member                      -> no access to any domain
"""

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole
from apps.core.permissions import IsTenantScoped
from apps.trainers.models import Trainer
from apps.analytics import services
from apps.analytics.serializers import (
    AttendanceAnalyticsSerializer,
    BookingAnalyticsSerializer,
    ClassAnalyticsSerializer,
    MembershipAnalyticsSerializer,
    PeriodSerializer,
    RevenueAnalyticsSerializer,
    TrainerAnalyticsSerializer,
    WorkoutAnalyticsSerializer,
)

BUSINESS_ROLES = ("owner", "manager")
OPERATIONAL_ROLES = ("owner", "manager", "front_desk")
TRAINER_SCOPED_ROLES = ("owner", "manager", "trainer")


def _envelope(period, data: dict) -> dict:
    """
    The one consistent response shape every Analytics endpoint returns
    — {"period": {...}, "data": {...}} — per the approved API Stability
    requirement. A future /analytics/dashboard/ aggregator can combine
    several of these verbatim without reshaping anything.
    """
    return {"period": PeriodSerializer(services.serialize_period(period)).data, "data": data}


def _resolve_trainer_scope(request):
    """
    Shared identity resolution for the two self-scoped domains
    (trainers, workouts): Owner/Manager see everything (returns None —
    services.py applies no scoping filter for None). A Trainer sees
    only their own data — resolved to their Trainer profile at this
    gym, which services.py filters by. Raises PermissionDenied if a
    user holds the "trainer" GymMembership role but has no matching
    Trainer profile yet (a real, if unusual, edge case — role and
    profile are separate models per the Trainers milestone).
    """
    is_staff = HasGymRole(*BUSINESS_ROLES)().has_permission(request, None)
    if is_staff:
        return None
    own_trainer = Trainer.objects.for_tenant(request.tenant).filter(user=request.user).first()
    if own_trainer is None:
        raise PermissionDenied("You do not have a trainer profile at this gym.")
    return own_trainer


class MembershipAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*BUSINESS_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        data = services.get_membership_analytics(request.tenant, period)
        serializer = MembershipAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))


class RevenueAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*BUSINESS_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        data = services.get_revenue_analytics(request.tenant, period)
        serializer = RevenueAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))


class AttendanceAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*OPERATIONAL_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        data = services.get_attendance_analytics(request.tenant, period)
        serializer = AttendanceAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))


class ClassAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*OPERATIONAL_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        data = services.get_class_analytics(request.tenant, period)
        serializer = ClassAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))


class BookingAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*OPERATIONAL_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        data = services.get_booking_analytics(request.tenant, period)
        serializer = BookingAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))


class TrainerAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*TRAINER_SCOPED_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        own_trainer = _resolve_trainer_scope(request)
        data = services.get_trainer_analytics(request.tenant, period, trainer=own_trainer)
        serializer = TrainerAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))


class WorkoutAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*TRAINER_SCOPED_ROLES)]

    def get(self, request):
        period = services.resolve_period(request)
        own_trainer = _resolve_trainer_scope(request)
        data = services.get_workout_analytics(request.tenant, period, trainer=own_trainer)
        serializer = WorkoutAnalyticsSerializer(data)
        return Response(_envelope(period, serializer.data))
