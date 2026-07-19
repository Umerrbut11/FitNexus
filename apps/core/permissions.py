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

    message = "No active tenant could be resolved for this request."

    def has_permission(self, request: Request, view: APIView) -> bool:
        return getattr(request, "tenant", None) is not None

    def has_object_permission(self, request: Request, view: APIView, obj) -> bool:
        tenant = getattr(request, "tenant", None)
        obj_gym = getattr(obj, "gym", None)
        return tenant is not None and obj_gym is not None and tenant == obj_gym
