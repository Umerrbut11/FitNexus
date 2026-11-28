"""
View for the Attendance API.

Queryset scoped via `.objects.for_tenant(request.tenant)`. `gym`
injected server-side from `request.tenant` in perform_create.
"""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.attendance.models import CheckIn
from apps.attendance.serializers import CheckInSerializer
from apps.core.permissions import IsTenantScoped


class CheckInViewSet(viewsets.ModelViewSet):
    """
    Owner/Manager/FrontDesk may view and manage every check-in at the
    gym (front desk routinely processes them). A plain Member may
    only view their OWN check-ins — never another member's — matching
    MembershipViewSet's exact staff-vs-self split.

    Deletion follows the model's own convention: CheckIn is
    soft-deleted (TenantScopedSoftDeleteModel), so DELETE via
    ModelViewSet's default destroy() triggers the model's overridden
    .delete() automatically — no extra view code needed.
    """

    serializer_class = CheckInSerializer

    def get_queryset(self):
        queryset = CheckIn.objects.for_tenant(self.request.tenant).select_related("user", "checked_in_by")
        if HasGymRole("owner", "manager", "front_desk")().has_permission(self.request, self):
            return queryset
        return queryset.filter(user=self.request.user)

    def get_permissions(self):
        # get_permissions() replaces DEFAULT_PERMISSION_CLASSES entirely
        # — IsAuthenticated must be explicit in every branch.
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole("owner", "manager", "front_desk") | IsResourceOwner())(),
            ]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole("owner", "manager", "front_desk")()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)