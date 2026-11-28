from django.db import transaction
from django.db.models import Q
from django.utils import timezone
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

    def destroy(self, request, pk=None):
        """
        DELETE /api/v1/members/<id>/ — remove a member from THIS gym (owner/manager).

        Nothing is erased, because payments, bookings and check-ins are business
        records the gym must keep. Instead the member:
          * loses access to this gym (their gym role is switched off),
          * has any running membership cancelled,
          * has their upcoming confirmed class bookings cancelled (frees the spots).
        Their account stays (it may be used at another gym), and staff can restore
        access later from the "Inactive members" list.
        """
        if not HasGymRole("owner", "manager")().has_permission(request, self):
            return Response(
                {"detail": "Only the owner or a manager can remove members."}, status=status.HTTP_403_FORBIDDEN
            )
        obj = self._queryset(request).filter(pk=pk).first()
        if obj is None:
            return Response({"detail": "Member not found."}, status=status.HTTP_404_NOT_FOUND)

        from apps.bookings.models import Booking

        now = timezone.now()
        with transaction.atomic():
            obj.is_active = False
            obj.save(update_fields=["is_active", "updated_at"])
            Membership.objects.for_tenant(request.tenant).filter(
                user=obj.user,
                status__in=[Membership.Status.ACTIVE, Membership.Status.PENDING, Membership.Status.FROZEN],
            ).update(status=Membership.Status.CANCELLED, updated_at=now)
            Booking.objects.for_tenant(request.tenant).filter(
                user=obj.user, status=Booking.Status.CONFIRMED, session__date__gte=timezone.localdate()
            ).update(
                status=Booking.Status.CANCELLED,
                cancelled_at=now,
                cancellation_reason="Member removed from the gym",
                updated_at=now,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

