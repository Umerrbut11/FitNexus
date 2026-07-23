from rest_framework import permissions, viewsets

from apps.accounts.permissions import HasGymRole
from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.classes.serializers import ClassScheduleSerializer, ClassSessionSerializer, ClassTypeSerializer
from apps.core.permissions import IsTenantScoped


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


class ClassTypeViewSet(TenantScopedModelViewSet):
    queryset = ClassType.objects
    serializer_class = ClassTypeSerializer


class ClassScheduleViewSet(TenantScopedModelViewSet):
    queryset = ClassSchedule.objects
    serializer_class = ClassScheduleSerializer


class ClassSessionViewSet(TenantScopedModelViewSet):
    queryset = ClassSession.objects
    serializer_class = ClassSessionSerializer
