"""
Team (staff) management for one gym — /api/v1/tenants/staff/.

  GET    staff/            list staff (owner, manager, front desk); ?include_inactive=true
  POST   staff/            add a staff member (owner, manager)
  PATCH  staff/<id>/       change role or switch access back on (owner, manager)
  DELETE staff/<id>/       remove from the team: access switched off, nothing erased

Who may manage whom:
  * the owner manages managers, front desk and trainers;
  * a manager manages front desk and trainers only;
  * nobody changes or removes an owner here, and nobody changes their own
    access (so a gym can never lock itself out).

Same anti-takeover rule as members and trainers (security review
2026-11-28): an e-mail that already has an account is linked, but its
password is never set from here.
"""

from __future__ import annotations

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import GymMembership, User
from apps.accounts.permissions import HasGymRole
from apps.core.display import display_name
from apps.core.permissions import IsTenantScoped

STAFF_ROLES = ("manager", "front_desk", "trainer")
MANAGEABLE_BY = {
    "owner": {"manager", "front_desk", "trainer"},
    "manager": {"front_desk", "trainer"},
}


def _my_role(request) -> str | None:
    m = GymMembership.objects.filter(gym=request.tenant, user=request.user, is_active=True).first()
    return m.role if m else None


def _represent(m: GymMembership) -> dict:
    return {
        "id": str(m.id),
        "user_id": m.user_id,
        "name": display_name(m.user),
        "first_name": m.user.first_name,
        "last_name": m.user.last_name,
        "email": m.user.email,
        "role": m.role,
        "is_active": m.is_active,
    }


class NewStaffSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(choices=STAFF_ROLES)

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        request = self.context["request"]
        if attrs["role"] not in MANAGEABLE_BY.get(_my_role(request), set()):
            raise serializers.ValidationError({"role": "You can't add someone with this role."})
        existing = User.objects.filter(email__iexact=attrs["email"]).first()
        attrs["existing_user"] = existing
        if existing is None:
            if not attrs["password"]:
                raise serializers.ValidationError({"password": "Choose a password for their new login."})
            try:
                validate_password(attrs["password"])
            except DjangoValidationError as exc:
                raise serializers.ValidationError({"password": list(exc.messages)}) from exc
            return attrs
        if attrs["password"]:
            raise serializers.ValidationError({
                "password": "An account with this e-mail already exists. Leave the password empty; "
                            "they keep their own password."
            })
        current = GymMembership.objects.filter(gym=request.tenant, user=existing).first()
        if current is not None and current.is_active:
            if current.role == GymMembership.Role.MEMBER:
                raise serializers.ValidationError({"email": "This person is an active member of this gym. "
                                                            "Remove them as a member first."})
            raise serializers.ValidationError({"email": "This person is already on the team."})
        return attrs


class GymStaffView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole("owner", "manager", "front_desk")()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole("owner", "manager")()]

    def get(self, request):
        memberships = (
            GymMembership.objects.filter(gym=request.tenant)
            .exclude(role=GymMembership.Role.MEMBER)
            .select_related("user")
            .order_by("-is_active", "role", "user__first_name", "user__email")
        )
        if request.query_params.get("include_inactive") != "true":
            memberships = memberships.filter(is_active=True)
        return Response([_represent(m) for m in memberships])

    def post(self, request):
        data = NewStaffSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        v = data.validated_data
        gym = request.tenant
        with transaction.atomic():
            user = v["existing_user"]
            if user is None:
                user = User.objects.create_user(
                    username=v["email"], email=v["email"], password=v["password"],
                    first_name=v["first_name"], last_name=v["last_name"],
                    role=User.Role.TRAINER if v["role"] == "trainer" else User.Role.MEMBER,
                )
            membership, created = GymMembership.objects.get_or_create(
                gym=gym, user=user, defaults={"role": v["role"], "is_active": True}
            )
            if not created:  # former member or former staff coming back
                membership.role = v["role"]
                membership.is_active = True
                membership.save(update_fields=["role", "is_active", "updated_at"])
            if v["role"] == "trainer":
                from apps.trainers.models import Trainer

                Trainer.objects.get_or_create(gym=gym, user=user)
        return Response(_represent(membership), status=status.HTTP_201_CREATED)


class GymStaffDetailView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole("owner", "manager")]

    def _target(self, request, pk):
        target = (
            GymMembership.objects.filter(gym=request.tenant, pk=pk)
            .exclude(role=GymMembership.Role.MEMBER)
            .select_related("user")
            .first()
        )
        if target is None:
            return None, Response({"detail": "Staff member not found."}, status=status.HTTP_404_NOT_FOUND)
        if target.user_id == request.user.id:
            return None, Response({"detail": "You can't change your own access."}, status=status.HTTP_403_FORBIDDEN)
        if target.role not in MANAGEABLE_BY.get(_my_role(request), set()):
            return None, Response({"detail": "You can't manage someone with this role."},
                                  status=status.HTTP_403_FORBIDDEN)
        return target, None

    def patch(self, request, pk):
        target, error = self._target(request, pk)
        if error:
            return error
        fields = []
        role = request.data.get("role")
        if role is not None:
            if role not in MANAGEABLE_BY.get(_my_role(request), set()):
                return Response({"role": ["You can't give this role."]}, status=status.HTTP_400_BAD_REQUEST)
            target.role = role
            fields.append("role")
            if role == "trainer":
                from apps.trainers.models import Trainer

                Trainer.objects.get_or_create(gym=request.tenant, user=target.user)
        if "is_active" in request.data:
            target.is_active = bool(request.data.get("is_active"))
            fields.append("is_active")
        if fields:
            target.save(update_fields=fields + ["updated_at"])
        return Response(_represent(target))

    def delete(self, request, pk):
        target, error = self._target(request, pk)
        if error:
            return error
        target.is_active = False
        target.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
