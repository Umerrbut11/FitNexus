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
