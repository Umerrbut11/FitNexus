"""
JWT authentication views.

Thin subclasses of SimpleJWT's built-in views, adding only
throttle_scope="auth" — the throttle rate itself
(REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["auth"] = "10/min") has been
configured since Phase 2 but had nothing attached to it until now.
Token behavior is entirely SimpleJWT's default: no custom serializers,
no custom claims, no custom token logic. SimpleJWT's built-in views
already set permission_classes=() (bypassing the project's global
IsAuthenticated default correctly — you can't require authentication
to log in), so no permission override is needed here either.
"""

from rest_framework_simplejwt.views import (
    TokenBlacklistView,
    TokenObtainPairView,
    TokenRefreshView,
)
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from apps.accounts.serializers import RegistrationSerializer


class LoginView(TokenObtainPairView):
    throttle_scope = "auth"


class RefreshView(TokenRefreshView):
    throttle_scope = "auth"


class LogoutView(TokenBlacklistView):
    throttle_scope = "auth"


class RegistrationView(generics.CreateAPIView):
    """Create a new user account without exposing password data."""

    serializer_class = RegistrationSerializer
    permission_classes = (permissions.AllowAny,)
    throttle_scope = "auth"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "id": user.pk,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "role": user.role,
            },
            status=status.HTTP_201_CREATED,
        )
