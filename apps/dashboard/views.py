"""
Views for the Dashboard API.

Three separate endpoints, per the approved architecture (not a single
branching endpoint):
  BusinessDashboardView — Owner + Manager (identical existing
    visibility across every Analytics domain, confirmed during Phase 1
    inspection — genuinely one dashboard, not two merged into one).
  TrainerDashboardView  — self-scoped, reusing the exact
    `_resolve_trainer_scope`-style identity resolution Analytics'
    own views already established.
  MemberDashboardView   — any role (matches Notifications' ANY_ROLE
    precedent: this is inherently self-scoped personal data, not a
    business-KPI domain Analytics gates by role).

All read-only (GET only). No caching in this milestone (approved
Decision b — deferred, documented as future work only).
"""

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole
from apps.analytics import services as analytics_services
from apps.classes.services import build_availability_lookup
from apps.core.permissions import IsTenantScoped
from apps.dashboard import services as dashboard_services
from apps.dashboard.serializers import (
    BusinessDashboardSerializer,
    MemberDashboardSerializer,
    TrainerDashboardSerializer,
)
from apps.trainers.models import Trainer

BUSINESS_ROLES = ("owner", "manager")
TRAINER_SCOPED_ROLES = ("owner", "manager", "trainer")
ANY_ROLE = ("owner", "manager", "front_desk", "trainer", "member")


def _sessions_context(gym, sessions):
    """
    Small, bounded (today-only) session list — but still built via the
    same batch-lookup pattern Scheduling & Calendar established, for
    the same reason: never leave within_trainer_availability's
    per-instance fallback to fire in a loop, however small.
    """
    instructor_ids = list({s.instructor_id for s in sessions})
    return {"availability_lookup": build_availability_lookup(gym, instructor_ids)}


class BusinessDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*BUSINESS_ROLES)]

    def get(self, request):
        period = analytics_services.resolve_period(request)
        data = dashboard_services.get_business_dashboard(request.tenant, period)

        sessions = list(data["todays_sessions"])
        context = {"request": request, **_sessions_context(request.tenant, sessions)}

        payload = {
            "period": analytics_services.serialize_period(period),
            "membership": data["membership"],
            "revenue": data["revenue"],
            "attendance": data["attendance"],
            "classes": data["classes"],
            "bookings": data["bookings"],
            "trainers": data["trainers"],
            "workouts": data["workouts"],
            "expiring_memberships": data["expiring_memberships"],
            "pending_payments": data["pending_payments"],
            "todays_sessions": sessions,
        }
        serializer = BusinessDashboardSerializer(payload, context=context)
        return Response(serializer.data)


class TrainerDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*TRAINER_SCOPED_ROLES)]

    def get(self, request):
        period = analytics_services.resolve_period(request)

        trainer = Trainer.objects.for_tenant(request.tenant).filter(user=request.user).first()
        if trainer is None:
            raise PermissionDenied("You do not have a trainer profile at this gym.")

        data = dashboard_services.get_trainer_dashboard(request.tenant, period, trainer=trainer)

        sessions = list(data["todays_sessions"])
        context = {"request": request, **_sessions_context(request.tenant, sessions)}

        payload = {
            "period": analytics_services.serialize_period(period),
            "trainer": data["trainer"],
            "workouts": data["workouts"],
            "todays_sessions": sessions,
        }
        serializer = TrainerDashboardSerializer(payload, context=context)
        return Response(serializer.data)


class MemberDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*ANY_ROLE)]

    def get(self, request):
        data = dashboard_services.get_member_dashboard(request.tenant, request.user)
        serializer = MemberDashboardSerializer(data, context={"request": request})
        return Response(serializer.data)
