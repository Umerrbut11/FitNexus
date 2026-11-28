"""
Serializers for Tenant Management and Gym Onboarding.
"""

from rest_framework import serializers

from apps.tenants.models import Gym
from apps.tenants.services import create_gym_with_owner


class GymSerializer(serializers.ModelSerializer):
    """
    Standard serializer for Gym profile details.
    """

    class Meta:
        model = Gym
        fields = [
            "id",
            "name",
            "slug",
            "business_type",
            "email",
            "phone_number",
            "website",
            "address_line1",
            "address_line2",
            "city",
            "state_province",
            "postal_code",
            "country",
            "timezone",
            "currency",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class GymOnboardingSerializer(serializers.ModelSerializer):
    """
    Serializer used during tenant onboarding. Accepts Gym details and
    provisions the requesting user as the initial Gym owner.
    """

    class Meta:
        model = Gym
        fields = [
            "id",
            "name",
            "slug",
            "business_type",
            "email",
            "phone_number",
            "website",
            "address_line1",
            "address_line2",
            "city",
            "state_province",
            "postal_code",
            "country",
            "timezone",
            "currency",
        ]
        read_only_fields = ["id"]

    def create(self, validated_data):
        owner = self.context["request"].user
        gym, _ = create_gym_with_owner(validated_data, owner=owner)
        return gym


class GymSettingsSerializer(GymSerializer):
    """
    What the Settings page may change through /api/v1/tenants/me/ (security
    review 2026-11-28): `is_active` (switching the whole gym off) is never
    writable here, and the time zone must be a real IANA zone name. Changing
    the web address (slug) is checked for owner-only in the view.
    """

    class Meta(GymSerializer.Meta):
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_timezone(self, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise serializers.ValidationError("Unknown time zone. Use a name like Asia/Karachi.") from exc
        return value

