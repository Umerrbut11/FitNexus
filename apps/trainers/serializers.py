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