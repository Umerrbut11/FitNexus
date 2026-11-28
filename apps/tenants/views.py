"""
Views for Tenant Management and Gym Onboarding API.
"""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import GymMembership
from apps.accounts.permissions import HasGymRole
from apps.core.permissions import IsTenantScoped
from apps.tenants.models import Gym
from apps.tenants.serializers import GymOnboardingSerializer, GymSerializer
from apps.tenants.services import update_gym

ANY_ROLE = ("owner", "manager", "front_desk", "trainer", "member")
MANAGEMENT_ROLES = ("owner", "manager")


class GymViewSet(viewsets.ModelViewSet):
    """
    ViewSet for Gym resources, tenant onboarding, and current gym profile management.
    """

    queryset = Gym.objects.all()
    serializer_class = GymSerializer

    def get_permissions(self):
        if self.action == "onboard":
            return [IsAuthenticated()]
        elif self.action == "me":
            if self.request.method in ["PATCH", "PUT"]:
                return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*MANAGEMENT_ROLES)()]
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*ANY_ROLE)()]
        return [IsAuthenticated()]

    @action(detail=False, methods=["post"], url_path="onboard")
    def onboard(self, request):
        """
        Onboards a new Gym tenant and assigns the authenticated user as Owner.
        """
        serializer = GymOnboardingSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        gym = serializer.save()
        return Response(GymSerializer(gym).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get", "patch", "put"], url_path="me")
    def me(self, request):
        """
        Retrieves or updates the currently resolved tenant Gym profile.
        """
        gym = request.tenant
        if request.method in ["PATCH", "PUT"]:
            serializer = GymSerializer(gym, data=request.data, partial=(request.method == "PATCH"))
            serializer.is_valid(raise_exception=True)
            updated_gym = update_gym(gym, serializer.validated_data)
            return Response(GymSerializer(updated_gym).data)

        return Response(GymSerializer(gym).data)


class GymOnboardingView(APIView):
    """
    Dedicated endpoint for tenant onboarding: POST /api/v1/tenants/onboard/
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = GymOnboardingSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        gym = serializer.save()
        return Response(GymSerializer(gym).data, status=status.HTTP_201_CREATED)


class GymProfileView(APIView):
    """
    Dedicated endpoint for current gym profile: GET / PATCH /api/v1/tenants/me/
    """

    def get_permissions(self):
        if self.request.method in ["PATCH", "PUT"]:
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*MANAGEMENT_ROLES)()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*ANY_ROLE)()]

    def get(self, request):
        data = GymSerializer(request.tenant).data
        data["role"] = GymMembership.objects.get(
            gym=request.tenant,
            user=request.user,
            is_active=True,
        ).role
        return Response(data)

    def patch(self, request):
        serializer = GymSerializer(request.tenant, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated_gym = update_gym(request.tenant, serializer.validated_data)
        return Response(GymSerializer(updated_gym).data)

    def put(self, request):
        serializer = GymSerializer(request.tenant, data=request.data, partial=False)
        serializer.is_valid(raise_exception=True)
        updated_gym = update_gym(request.tenant, serializer.validated_data)
        return Response(GymSerializer(updated_gym).data)
