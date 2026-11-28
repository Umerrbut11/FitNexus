from datetime import timedelta

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, MembershipPlan


class ManagedMemberSerializer(serializers.Serializer):
    """Combined member account + gym role + latest membership representation."""

    id = serializers.IntegerField(source="user.id", read_only=True)
    membership_role_id = serializers.UUIDField(source="gym_membership.id", read_only=True)
    email = serializers.EmailField()
    first_name = serializers.CharField(required=True, allow_blank=False)
    last_name = serializers.CharField(required=True, allow_blank=False)
    password = serializers.CharField(write_only=True, required=False, min_length=10)
    is_active = serializers.BooleanField(required=False, default=True)
    membership_id = serializers.UUIDField(source="membership.id", read_only=True, allow_null=True)
    plan_id = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    plan_name = serializers.CharField(source="membership.plan.name", read_only=True, allow_null=True)
    status = serializers.ChoiceField(choices=Membership.Status.choices, required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False, allow_null=True)
    auto_renew = serializers.BooleanField(required=False)

    def validate_email(self, value):
        return value.strip().lower()

    def validate_password(self, value):
        # Security review 2026-11-28: same password rules as the rest of the site.
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from exc
        return value

    def validate_plan_id(self, value):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            raise serializers.ValidationError("No active tenant could be resolved.")
        if not MembershipPlan.objects.for_tenant(tenant).filter(id=value, is_active=True).exists():
            raise serializers.ValidationError("Membership plan is not active at this gym.")
        return value

    def _existing_user(self, email):
        try:
            return User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            return None

    def validate(self, attrs):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            raise serializers.ValidationError("No active tenant could be resolved.")

        instance = self.context.get("member_instance")
        if instance is None:
            existing = self._existing_user(attrs["email"])
            if existing is not None:
                gym_roles = GymMembership.objects.filter(gym=tenant, user=existing)
                conflicting = gym_roles.exclude(role=GymMembership.Role.MEMBER).filter(is_active=True).exists()
                if conflicting:
                    raise serializers.ValidationError({"email": "This user already has a staff role at this gym."})
            if not attrs.get("password") and existing is None:
                raise serializers.ValidationError({"password": "Password is required for a new member account."})
            # Security review 2026-11-28: an existing account belongs to its
            # owner. Staff may add it as a member here, but never set its
            # password (that allowed taking over any account, e.g. another
            # gym's owner, by "adding" their e-mail with a new password).
            if existing is not None and attrs.get("password"):
                raise serializers.ValidationError(
                    {
                        "password": (
                            "An account with this e-mail already exists. Leave the password empty "
                            "to add them as a member; they keep their own password."
                        )
                    }
                )
            if attrs.get("plan_id") is None:
                raise serializers.ValidationError({"plan_id": "A membership plan is required for a new member."})
        else:
            user = instance["user"]
            # Security review 2026-11-28: the account may also be used at other
            # gyms. Only change log-in details of accounts that belong to THIS
            # gym alone; otherwise staff here could take over the person's
            # access everywhere.
            changes_login = bool(attrs.get("password")) or (
                attrs.get("email") and attrs["email"].lower() != user.email.lower()
            )
            if changes_login and GymMembership.objects.filter(user=user).exclude(gym=tenant).exists():
                raise serializers.ValidationError(
                    "This person also uses their account at another gym, so only they can change "
                    "their e-mail or password."
                )
            if attrs.get("email") and attrs["email"].lower() != instance["user"].email.lower():
                if User.objects.filter(email__iexact=attrs["email"]).exclude(pk=instance["user"].pk).exists():
                    raise serializers.ValidationError({"email": "A user with this email already exists."})

        start = attrs.get("start_date")
        end = attrs.get("end_date")
        plan_id = attrs.get("plan_id")
        if start and end and end <= start:
            raise serializers.ValidationError({"end_date": "End date must be after start date."})
        if plan_id and start and end is None:
            plan = MembershipPlan.objects.for_tenant(tenant).get(pk=plan_id)
            attrs["end_date"] = start + timedelta(days=plan.duration_days)
        return attrs

    def create(self, validated_data):
        request = self.context["request"]
        gym = request.tenant
        password = validated_data.pop("password", None)
        plan_id = validated_data.pop("plan_id")
        start_date = validated_data.pop("start_date", timezone.localdate())
        end_date = validated_data.pop("end_date", None)
        status_value = validated_data.pop("status", Membership.Status.ACTIVE)
        auto_renew = validated_data.pop("auto_renew", False)
        is_active = validated_data.pop("is_active", True)

        plan = MembershipPlan.objects.for_tenant(gym).get(pk=plan_id)
        if end_date is None:
            end_date = start_date + timedelta(days=plan.duration_days)

        with transaction.atomic():
            email = validated_data.pop("email").lower()
            user = self._existing_user(email)
            if user is None:
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=validated_data.pop("first_name"),
                    last_name=validated_data.pop("last_name"),
                    role=User.Role.MEMBER,
                )
            else:
                # Existing account: link it, but leave its name and password
                # alone (validate() already refused a password).
                validated_data.pop("first_name", None)
                validated_data.pop("last_name", None)

            gym_membership, _ = GymMembership.objects.get_or_create(
                gym=gym,
                user=user,
                defaults={"role": GymMembership.Role.MEMBER, "is_active": is_active},
            )
            if gym_membership.role != GymMembership.Role.MEMBER:
                raise serializers.ValidationError("This user already has a staff role at this gym.")
            if gym_membership.is_active != is_active:
                gym_membership.is_active = is_active
                gym_membership.save(update_fields=["is_active", "updated_at"])

            membership = Membership.objects.create(
                gym=gym,
                user=user,
                plan=plan,
                status=status_value,
                start_date=start_date,
                end_date=end_date,
                auto_renew=auto_renew,
            )
        return {"user": user, "gym_membership": gym_membership, "membership": membership}

    def update(self, instance, validated_data):
        request = self.context["request"]
        user = instance["user"]
        gym_membership = instance["gym_membership"]
        membership = instance.get("membership")

        password = validated_data.pop("password", None)
        plan_id = validated_data.pop("plan_id", None)
        is_active = validated_data.pop("is_active", None)

        user.email = validated_data.pop("email", user.email)
        user.first_name = validated_data.pop("first_name", user.first_name)
        user.last_name = validated_data.pop("last_name", user.last_name)
        if password:
            user.set_password(password)
        fields = ["email", "first_name", "last_name"] + (["password"] if password else [])
        user.save(update_fields=fields)

        if is_active is not None:
            gym_membership.is_active = is_active
            gym_membership.save(update_fields=["is_active", "updated_at"])

        if membership is not None:
            plan_changed = plan_id is not None
            start_changed = "start_date" in validated_data
            end_supplied = "end_date" in validated_data
            if plan_changed:
                membership.plan = MembershipPlan.objects.for_tenant(request.tenant).get(pk=plan_id)
            for field in ("status", "start_date", "end_date", "auto_renew"):
                if field in validated_data:
                    setattr(membership, field, validated_data[field])
            if (plan_changed or start_changed) and not end_supplied:
                membership.end_date = membership.start_date + timedelta(days=membership.plan.duration_days)
            membership.save()

        return {"user": user, "gym_membership": gym_membership, "membership": membership}

    def to_representation(self, instance):
        """Flatten the combined user/gym-membership/membership object for API output."""
        user = instance["user"]
        gym_membership = instance["gym_membership"]
        membership = instance.get("membership")

        return {
            "id": user.id,
            "membership_role_id": str(gym_membership.id),
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "is_active": gym_membership.is_active,
            "membership_id": str(membership.id) if membership else None,
            "plan_id": str(membership.plan_id) if membership else None,  # so Edit can show the current plan
            "plan_name": membership.plan.name if membership else None,
            "status": membership.status if membership else None,
            "start_date": membership.start_date if membership else None,
            "end_date": membership.end_date if membership else None,
            "auto_renew": membership.auto_renew if membership else False,
        }

