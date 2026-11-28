from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.accounts.models import User


class RegistrationSerializer(serializers.ModelSerializer):
    """Validate and create users registered through the public API."""

    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ("email", "password", "first_name", "last_name")
        extra_kwargs = {
            "first_name": {"required": True, "allow_blank": False},
            "last_name": {"required": True, "allow_blank": False},
        }

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        # Security review 2026-11-28: apply AUTH_PASSWORD_VALIDATORS (length,
        # common passwords, all-numeric, similar to name/e-mail).
        candidate = User(email=attrs.get("email", ""), first_name=attrs.get("first_name", ""),
                         last_name=attrs.get("last_name", ""))
        try:
            validate_password(attrs.get("password", ""), user=candidate)
        except Exception as exc:  # django ValidationError -> DRF error on the field
            raise serializers.ValidationError({"password": list(getattr(exc, "messages", [str(exc)]))}) from exc
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        email = validated_data["email"]
        return User.objects.create_user(
            username=email,
            password=password,
            role=User.Role.MEMBER,
            **validated_data,
        )
