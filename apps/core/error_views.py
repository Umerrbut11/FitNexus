"""GET /api/v1/errors/ — built-in error tracking for the gym's owner (checklist 2027-01-02)."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole
from apps.core.models import ErrorEvent
from apps.core.permissions import IsTenantScoped

FIELDS = ("id", "source", "error_type", "location", "route", "count", "first_seen", "last_seen", "last_request_id")


class ErrorEventsView(APIView):
    """This gym's crashes, newest first (at most 100 kinds). Owner only; other gyms' rows never."""

    def get_permissions(self):
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole("owner")()]

    def get(self, request):
        rows = ErrorEvent.objects.filter(gym=request.tenant).order_by("-last_seen").values(*FIELDS)[:100]
        return Response({"results": list(rows)})
