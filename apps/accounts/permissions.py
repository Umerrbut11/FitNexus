"""
Role- and ownership-based DRF permissions for the accounts domain.

Both HasGymRole and IsResourceOwner are implemented as factory
functions returning a dynamically-created permission class, not as
directly-parametrized classes. This is the standard DRF pattern for
parametrized permissions: DRF's default get_permissions() instantiates
each entry in `permission_classes` with zero arguments
(`permission()`), so a class needing constructor arguments (roles, an
owner field) must be produced by a factory that returns a ready-to-
instantiate class, not a pre-built instance. Both permissions use this
same pattern for consistency — one customization mechanism, not two.
"""

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.models import GymMembership


def HasGymRole(*roles: str):
    """
    Factory returning a permission class requiring the requesting
    user to hold one of `roles` via an active GymMembership at
    request.tenant.

    Depends on request.tenant already being resolved and validated —
    list IsTenantScoped before this in permission_classes (or compose
    via `IsTenantScoped & HasGymRole(...)`). This class does not
    re-resolve or re-validate tenancy itself; it only adds the role
    check on top, avoiding duplicated tenant logic.

    Usage:
        permission_classes = [IsTenantScoped, HasGymRole("owner", "manager")]
        # or composed:
        permission_classes = [IsTenantScoped & HasGymRole("owner", "manager")]
    """

    class _HasGymRole(BasePermission):
        message = f"Requires one of the following roles: {', '.join(roles)}."

        def has_permission(self, request: Request, view: APIView) -> bool:
            tenant = getattr(request, "tenant", None)
            user = getattr(request, "user", None)
            if tenant is None or user is None or not user.is_authenticated:
                return False
            return GymMembership.objects.filter(
                gym=tenant,
                user=user,
                role__in=roles,
                is_active=True,
            ).exists()

    return _HasGymRole


def IsResourceOwner(owner_field: str = "user"):
    """
    Factory returning an object-level permission class requiring
    request.user to match obj.<owner_field>. `owner_field` supports
    Django's "__" attribute-traversal convention for indirect
    ownership (e.g. "created_by__user" for WorkoutPlan, which is
    owned via a Trainer, not a User, directly).

    has_permission always returns True: there is no object yet at
    list/create time, so the real check happens entirely in
    has_object_permission, which DRF calls automatically for
    retrieve/update/destroy-style actions.

    Usage:
        permission_classes = [IsResourceOwner()]                     # obj.user
        permission_classes = [IsResourceOwner("requested_by")]       # obj.requested_by
        permission_classes = [IsResourceOwner("created_by__user")]   # obj.created_by.user
    """

    class _IsResourceOwner(BasePermission):
        message = "You do not have permission to access this resource."

        def has_permission(self, request: Request, view: APIView) -> bool:
            return True

        def has_object_permission(self, request: Request, view: APIView, obj) -> bool:
            user = getattr(request, "user", None)
            if user is None or not user.is_authenticated:
                return False
            owner = obj
            for part in owner_field.split("__"):
                owner = getattr(owner, part, None)
                if owner is None:
                    return False
            return owner == user

    return _IsResourceOwner
