from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import GymMembership
from apps.accounts.permissions import HasGymRole
from apps.core.permissions import IsTenantScoped
from apps.memberships.member_serializers import ManagedMemberSerializer
from apps.memberships.models import Membership


STAFF_ROLES = ("owner", "manager", "front_desk")


class MemberViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*STAFF_ROLES)]

    def _queryset(self, request):
        return GymMembership.objects.for_tenant(request.tenant).filter(
            role=GymMembership.Role.MEMBER
        ).select_related("user")

    def _representation(self, gym_membership):
        membership = (
            Membership.objects.for_tenant(gym_membership.gym)
            .filter(user=gym_membership.user)
            .select_related("plan")
            .order_by("-start_date", "-created_at")
            .first()
        )
        return {
            "user": gym_membership.user,
            "gym_membership": gym_membership,
            "membership": membership,
        }

    def list(self, request):
        queryset = self._queryset(request)
        active = request.query_params.get("active")
        search = request.query_params.get("search", "").strip()
        if active in {"true", "false"}:
            queryset = queryset.filter(is_active=(active == "true"))
        if search:
            queryset = queryset.filter(
                Q(user__email__icontains=search)
                | Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
            )

        results = [ManagedMemberSerializer(self._representation(obj), context={"request": request}).data for obj in queryset]
        return Response({"count": len(results), "results": results})

    def retrieve(self, request, pk=None):
        obj = self._queryset(request).filter(pk=pk).first()
        if obj is None:
            return Response({"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ManagedMemberSerializer(self._representation(obj), context={"request": request}).data)

    def create(self, request):
        serializer = ManagedMemberSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.save()
        return Response(
            ManagedMemberSerializer(data, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, pk=None):
        obj = self._queryset(request).filter(pk=pk).first()
        if obj is None:
            return Response({"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND)
        instance = self._representation(obj)
        serializer = ManagedMemberSerializer(
            instance=instance,
            data=request.data,
            partial=False,
            context={"request": request, "member_instance": instance},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.save()
        return Response(ManagedMemberSerializer(data, context={"request": request}).data)

    def partial_update(self, request, pk=None):
        obj = self._queryset(request).filter(pk=pk).first()
        if obj is None:
            return Response({"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND)
        instance = self._representation(obj)
        serializer = ManagedMemberSerializer(
            instance=instance,
            data=request.data,
            partial=True,
            context={"request": request, "member_instance": instance},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.save()
        return Response(ManagedMemberSerializer(data, context={"request": request}).data)
