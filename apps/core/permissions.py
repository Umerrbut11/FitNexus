"""
Base DRF permission classes.

Concrete role-based permissions (HasGymRole, IsResourceOwner, etc.)
are implemented in Phase 4 (Authentication & Authorization) once the
`accounts.GymMembership` model exists. This module defines the base
contract now so Phase 4 composes on top of a stable interface rather
than inventing conventions mid-project.
"""

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView


class IsTenantScoped(BasePermission):
    """
    Base permission ensuring a request has a resolved tenant before
    any tenant-scoped view logic runs. Concrete viewsets for
    tenant-scoped resources (bookings, classes, memberships, ...)
    should include this in their permission_classes.

    Object-level check additionally verifies the object's `gym`
    matches `request.tenant` — this is the defense-in-depth layer
    protecting against ID-guessing across tenants even if a query is
    somehow under-scoped upstream.
    """

    message = "No active gym could be resolved for this request, or you are not a member of it."

    def has_permission(self, request: Request, view: APIView) -> bool:
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return False
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            # Anonymous access is decided by the view's other permissions
            # (e.g. IsAuthenticated); a resolved tenant is all this checks.
            return True
        # Security review 2026-11-28: a resolved gym is not enough. The user
        # must hold an ACTIVE role at THIS gym, otherwise anyone logged in at
        # gym B could read gym A's data via A's subdomain or X-Tenant-ID.
        from apps.accounts.models import GymMembership

        return GymMembership.objects.filter(gym=tenant, user=user, is_active=True).exists()

    def has_object_permission(self, request: Request, view: APIView, obj) -> bool:
        tenant = getattr(request, "tenant", None)
        obj_gym = getattr(obj, "gym", None)
        return tenant is not None and obj_gym is not None and tenant == obj_gym
