"""
Views for the Memberships API.

Every queryset is scoped via `.objects.for_tenant(request.tenant)` —
never `.objects.all()` — per the project's tenant-isolation
convention. `gym` is never accepted from the client; it's always
injected server-side from `request.tenant` in perform_create.
"""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.core.permissions import IsTenantScoped
from apps.memberships.models import Membership, MembershipPlan
from apps.memberships.serializers import MembershipPlanSerializer, MembershipSerializer


class MembershipPlanViewSet(viewsets.ModelViewSet):
    """
    Any authenticated, tenant-resolved user (any role) may view the
    plan catalog — browsing available plans isn't sensitive. Only
    Owner/Manager may create, modify, or retire plans: pricing and
    catalog decisions are an ownership/management concern, not a
    front-desk or member one.
    """

    serializer_class = MembershipPlanSerializer

    def get_queryset(self):
        return MembershipPlan.objects.for_tenant(self.request.tenant)

    def get_permissions(self):
        # IMPORTANT: overriding get_permissions() replaces the permission
        # list entirely — it does NOT layer on top of
        # settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]. Every
        # branch here must explicitly include IsAuthenticated; omitting
        # it (as an earlier version of this file did) lets anonymous
        # requests through whenever IsTenantScoped alone is satisfied.
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated(), IsTenantScoped()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole("owner", "manager")()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class MembershipViewSet(viewsets.ModelViewSet):
    """
    Owner/Manager/FrontDesk may view and manage every membership at
    the gym (front desk routinely handles sign-ups). A plain Member
    may only view their OWN membership record(s) — never another
    member's — and cannot create or modify memberships at all: that's
    a staff action, not self-service, matching how gyms actually
    operate membership terms.
    """

    serializer_class = MembershipSerializer

    def get_queryset(self):
        queryset = Membership.objects.for_tenant(self.request.tenant).select_related("user", "plan")
        if HasGymRole("owner", "manager", "front_desk")().has_permission(self.request, self):
            return queryset
        return queryset.filter(user=self.request.user)

    def get_permissions(self):
        # See the note in MembershipPlanViewSet.get_permissions() above —
        # same fix, same reason: IsAuthenticated must be explicit here.
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole("owner", "manager", "front_desk") | IsResourceOwner())(),
            ]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole("owner", "manager", "front_desk")()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)
