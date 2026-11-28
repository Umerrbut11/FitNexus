"""
Serializers for the Trainers API.

Mirrors CheckInSerializer's architecture: `gym` is never client-writable
— it is injected server-side in the view's perform_create/perform_update
from `request.tenant`. Cross-tenant FK references (e.g. assigning a
Certification to a Trainer from another gym) are rejected explicitly
here in addition to the model-level `clean()` guards, so invalid data
is caught at the API boundary with a proper 400 instead of surfacing
as an IntegrityError or falling through to full_clean() in save().

Trainer/Certification/TrainerAvailability FK querysets are scoped to
the current tenant in __init__ (not just validated in validate_*),
matching the Attendance serializer style — this keeps invalid
cross-tenant options out of browsable-API dropdowns entirely, in
addition to rejecting them server-side.
"""

from rest_framework import serializers

from apps.accounts.models import GymMembership
from apps.core.display import UserEmailField, UserNameField
from apps.trainers.models import Certification, Trainer, TrainerAvailability


class CertificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Certification
        fields = [
            "id",
            "trainer",
            "name",
            "issuing_body",
            "credential_id",
            "issued_date",
            "expiry_date",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["trainer"].queryset = Trainer.objects.for_tenant(request.tenant)

    def validate_trainer(self, trainer):
        request = self.context.get("request")
        if request is not None and trainer.gym_id != request.tenant.id:
            raise serializers.ValidationError("Trainer does not belong to this gym.")
        return trainer

    def validate(self, attrs):
        issued_date = attrs.get("issued_date", getattr(self.instance, "issued_date", None))
        expiry_date = attrs.get("expiry_date", getattr(self.instance, "expiry_date", None))

        if (
            expiry_date is not None
            and issued_date is not None
            and expiry_date <= issued_date
        ):
            raise serializers.ValidationError(
                {"expiry_date": "Expiry date must be after issued date."}
            )

        return attrs


class TrainerAvailabilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = TrainerAvailability
        fields = [
            "id",
            "trainer",
            "day_of_week",
            "start_time",
            "end_time",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["trainer"].queryset = Trainer.objects.for_tenant(request.tenant)

    def validate_trainer(self, trainer):
        request = self.context.get("request")
        if request is not None and trainer.gym_id != request.tenant.id:
            raise serializers.ValidationError("Trainer does not belong to this gym.")
        return trainer

    def validate(self, attrs):
        start_time = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end_time = attrs.get("end_time", getattr(self.instance, "end_time", None))

        if (
            start_time is not None
            and end_time is not None
            and end_time <= start_time
        ):
            raise serializers.ValidationError(
                {"end_time": "End time must be after start time."}
            )

        return attrs


class TrainerSerializer(serializers.ModelSerializer):
    user_name = UserNameField("user")
    user_email = UserEmailField("user")

    certifications = CertificationSerializer(many=True, read_only=True)
    availability_slots = TrainerAvailabilitySerializer(many=True, read_only=True)

    class Meta:
        model = Trainer
        fields = [
            "id",
            "user",
            "user_name",
            "user_email",
            "bio",
            "specialties",
            "years_of_experience",
            "is_active",
            "certifications",
            "availability_slots",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["user"].queryset = self.fields["user"].queryset.filter(
                gym_memberships__gym=request.tenant
            ).distinct()

    def validate_user(self, user):
        request = self.context.get("request")
        if request is not None:
            is_member = GymMembership.objects.filter(
                gym=request.tenant,
                user=user,
            ).exists()

            if not is_member:
                raise serializers.ValidationError(
                    "User is not a member of this gym."
                )

        return user

    def validate(self, attrs):
        request = self.context.get("request")
        user = attrs.get("user", getattr(self.instance, "user", None))

        if request is not None and user is not None:
            queryset = Trainer.objects.for_tenant(request.tenant).filter(user=user)

            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)

            if queryset.exists():
                raise serializers.ValidationError(
                    {
                        "user": "This user already has a trainer profile at this gym."
                    }
                )

        return attrs

class NewTrainerAccountSerializer(serializers.Serializer):
    """
    POST /api/v1/trainers/new-account/ — add a trainer by name and e-mail in one
    step: creates their login (if they don't have one), gives them the trainer
    role at this gym and creates the trainer profile.

    Same anti-takeover rule as adding members (security review 2026-11-28): if
    the e-mail already has an account, it is linked but its password is never
    set from here — the person keeps their own password.
    """

    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, allow_blank=True, required=False, default="")
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, default="")
    bio = serializers.CharField(required=False, allow_blank=True, default="")
    specialties = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    years_of_experience = serializers.IntegerField(min_value=0, max_value=80, required=False, default=0)

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError

        from apps.accounts.models import User

        tenant = self.context["request"].tenant
        existing = User.objects.filter(email__iexact=attrs["email"]).first()
        attrs["existing_user"] = existing
        if existing is None:
            if not attrs["password"]:
                raise serializers.ValidationError({"password": "Choose a password for the trainer's new login."})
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
        role = GymMembership.objects.filter(gym=tenant, user=existing).first()
        if role is not None and role.role == GymMembership.Role.MEMBER and role.is_active:
            raise serializers.ValidationError({"email": "This person is a member of this gym, not staff."})
        # Owner/manager/front desk may also coach: they keep their role and get a profile.
        if Trainer.objects.for_tenant(tenant).filter(user=existing).exists():
            raise serializers.ValidationError({"email": "This person already has a trainer profile at this gym."})
        return attrs

    def create(self, validated_data):
        from django.db import transaction

        from apps.accounts.models import User

        gym = self.context["request"].tenant
        user = validated_data["existing_user"]
        with transaction.atomic():
            if user is None:
                user = User.objects.create_user(
                    username=validated_data["email"],
                    email=validated_data["email"],
                    password=validated_data["password"],
                    first_name=validated_data["first_name"],
                    last_name=validated_data["last_name"],
                    role=User.Role.TRAINER,
                )
            role = GymMembership.objects.filter(gym=gym, user=user).first()
            if role is None:
                GymMembership.objects.create(gym=gym, user=user, role=GymMembership.Role.TRAINER)
            elif role.role == GymMembership.Role.MEMBER or not role.is_active:
                # A former (inactive) member or inactive staff coming back as a trainer.
                role.role = GymMembership.Role.TRAINER if role.role == GymMembership.Role.MEMBER else role.role
                role.is_active = True
                role.save(update_fields=["role", "is_active", "updated_at"])
            return Trainer.objects.create(
                gym=gym,
                user=user,
                bio=validated_data["bio"],
                specialties=validated_data["specialties"],
                years_of_experience=validated_data["years_of_experience"],
            )
