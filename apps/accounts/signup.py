"""
New gym sign-up from the web: POST /api/v1/accounts/web/signup/

Creates, in ONE database transaction, the owner's account, the gym and the
owner role, then logs the owner in with the same HttpOnly cookies as the
normal web login. If anything is invalid (weak password, e-mail already
registered, gym web address taken) nothing at all is created.

An e-mail that already has an account is refused (sign in instead): this
endpoint never touches an existing account. CSRF is required, and the "auth"
rate limit applies, like the web login.
"""

from __future__ import annotations

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.cookie_auth import set_auth_cookies
from apps.accounts.models import User
from apps.accounts.web_auth_views import _CsrfProtectedPost
from apps.core.features import features
from apps.tenants.models import Gym, subdomain_slug_validator
from apps.tenants.services import create_gym_with_owner

# Web addresses that would clash with the site's own subdomains.
RESERVED_SLUGS = {"www", "api", "app", "admin", "static", "media", "mail", "login", "signup", "help", "support",
                  "fitnexus", "staging", "dev", "test"}


class SignupSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    gym_name = serializers.CharField(max_length=150)
    gym_slug = serializers.CharField(max_length=50)
    gym_phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    gym_city = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    gym_email = serializers.EmailField(required=False, allow_blank=True, default="")

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This e-mail already has a FitNexus account. Sign in instead.")
        return value

    def validate_gym_slug(self, value):
        value = value.strip().lower()
        try:
            subdomain_slug_validator(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                "Use lowercase letters, numbers and single hyphens only (e.g. iron-gym-multan)."
            ) from exc
        if value in RESERVED_SLUGS or Gym.objects.filter(slug=value).exists():
            raise serializers.ValidationError("This web address is taken. Try another.")
        return value

    def validate(self, attrs):
        try:
            validate_password(attrs["password"], user=User(email=attrs.get("email", ""),
                                                          first_name=attrs.get("first_name", "")))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        gym_email = (attrs.get("gym_email") or attrs["email"]).strip().lower()
        if Gym.objects.filter(email__iexact=gym_email).exists():
            raise serializers.ValidationError({"gym_email": "Another gym already uses this e-mail."})
        attrs["gym_email"] = gym_email
        return attrs


class SignupView(_CsrfProtectedPost):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        if not features()["gym_signup"]:  # feature flag FEATURE_GYM_SIGNUP
            return Response({"detail": "New gym sign-ups are closed right now."}, status=status.HTTP_403_FORBIDDEN)
        data = SignupSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        with transaction.atomic():
            user = User.objects.create_user(
                username=v["email"], email=v["email"], password=v["password"],
                first_name=v["first_name"], last_name=v["last_name"], role=User.Role.OWNER,
            )
            gym, _ = create_gym_with_owner(
                {
                    "name": v["gym_name"], "slug": v["gym_slug"], "email": v["gym_email"],
                    "phone_number": v["gym_phone"], "city": v["gym_city"], "country": "PK",
                    "timezone": "Asia/Karachi", "currency": "PKR",
                },
                owner=user,
            )
        refresh = RefreshToken.for_user(user)
        response = Response({"email": user.email, "gym_id": str(gym.id), "gym_slug": gym.slug},
                            status=status.HTTP_201_CREATED)
        set_auth_cookies(response, access=str(refresh.access_token), refresh=str(refresh))
        return response
