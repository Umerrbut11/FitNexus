"""
Views for the Trainers API.

Mirrors CheckInViewSet's architecture exactly: two-branch
get_permissions() (list/retrieve vs everything else), get_queryset()
scoped via `.objects.for_tenant(request.tenant)`, and `gym` injected
server-side from `request.tenant` in perform_create — never
client-writable.

Staff (Owner/Manager) may view and manage every Trainer/Certification/
TrainerAvailability record at the gym. A non-staff user may only view
their own — via IsResourceOwner, composed with HasGymRole exactly as
CheckInViewSet composes it for Member vs front-desk. Certification and
TrainerAvailability are owned indirectly through their `trainer` FK,
so IsResourceOwner's "__" traversal ("trainer__user") is used instead
of the default "user".

Soft-delete behavior is delegated to the model, matching the existing
Attendance API pattern.
"""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.core.permissions import IsTenantScoped
from apps.trainers.models import Certification, Trainer, TrainerAvailability
from apps.trainers.serializers import (
    NewTrainerAccountSerializer,
    CertificationSerializer,
    TrainerAvailabilitySerializer,
    TrainerSerializer,
)


class TrainerViewSet(viewsets.ModelViewSet):
    """
    Owner/Manager may view and manage every trainer profile at the gym.
    Non-staff users may only view their own trainer profile.
    """

    serializer_class = TrainerSerializer

    def get_queryset(self):
        queryset = Trainer.objects.for_tenant(self.request.tenant).select_related("user")

        is_staff = HasGymRole("owner", "manager")().has_permission(
            self.request, self
        )

        if is_staff:
            return queryset

        return queryset.filter(user=self.request.user)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole("owner", "manager") | IsResourceOwner())(),
            ]

        return [
            IsAuthenticated(),
            IsTenantScoped(),
            HasGymRole("owner", "manager")(),
        ]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)

    @action(detail=False, methods=["post"], url_path="new-account")
    def new_account(self, request):
        """Owner/manager: add a trainer by name + e-mail (creates the login if needed)."""
        serializer = NewTrainerAccountSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        trainer = serializer.save()
        return Response(TrainerSerializer(trainer, context={"request": request}).data, status=status.HTTP_201_CREATED)


class CertificationViewSet(viewsets.ModelViewSet):
    """
    Owner/Manager may view and manage every certification at the gym.
    Non-staff users may only view certifications belonging to their own
    trainer profile.
    """

    serializer_class = CertificationSerializer

    def get_queryset(self):
        queryset = Certification.objects.for_tenant(self.request.tenant)

        is_staff = HasGymRole("owner", "manager")().has_permission(
            self.request, self
        )

        if is_staff:
            return queryset

        return queryset.filter(trainer__user=self.request.user)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (
                    HasGymRole("owner", "manager")
                    | IsResourceOwner("trainer__user")
                )(),
            ]

        return [
            IsAuthenticated(),
            IsTenantScoped(),
            HasGymRole("owner", "manager")(),
        ]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class TrainerAvailabilityViewSet(viewsets.ModelViewSet):
    """
    Owner/Manager may view and manage every availability slot at the gym.
    Non-staff users may only view availability belonging to their own
    trainer profile.
    """

    serializer_class = TrainerAvailabilitySerializer

    def get_queryset(self):
        queryset = TrainerAvailability.objects.for_tenant(self.request.tenant)

        is_staff = HasGymRole("owner", "manager")().has_permission(
            self.request, self
        )

        if is_staff:
            return queryset

        return queryset.filter(trainer__user=self.request.user)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (
                    HasGymRole("owner", "manager")
                    | IsResourceOwner("trainer__user")
                )(),
            ]

        return [
            IsAuthenticated(),
            IsTenantScoped(),
            HasGymRole("owner", "manager")(),
        ]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)