"""
Cookie-based login endpoints used by the FitNexus web app (see cookie_auth.py).

    POST /api/v1/accounts/web/login/    {email, password} -> sets HttpOnly cookies
    POST /api/v1/accounts/web/refresh/  uses the fn_refresh cookie -> new cookies
    POST /api/v1/accounts/web/logout/   blacklists the refresh token, clears cookies
    GET  /api/v1/accounts/web/session/  who is logged in (401 if nobody)

No token is ever put in a response body here, so page scripts never see one.
All POSTs require the CSRF header (X-CSRFToken), including login, which stops
another website from logging a visitor into an attacker's account.
"""

from __future__ import annotations

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.cookie_auth import (
    REFRESH_COOKIE,
    clear_auth_cookies,
    enforce_csrf,
    set_auth_cookies,
)


class _CsrfProtectedPost(APIView):
    authentication_classes: list = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "POST":
            enforce_csrf(request)


class WebLoginView(_CsrfProtectedPost):
    def post(self, request):
        serializer = TokenObtainPairSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, InvalidToken):
            return Response({"detail": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)
        except Exception:  # serializer raises AuthenticationFailed for wrong credentials
            return Response({"detail": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)
        user = serializer.user
        response = Response({"email": user.email, "first_name": user.first_name, "last_name": user.last_name})
        set_auth_cookies(response, access=serializer.validated_data["access"],
                         refresh=serializer.validated_data["refresh"])
        return response


class WebRefreshView(_CsrfProtectedPost):
    def post(self, request):
        refresh = request.COOKIES.get(REFRESH_COOKIE)
        if not refresh:
            return Response({"detail": "Not logged in."}, status=status.HTTP_401_UNAUTHORIZED)
        serializer = TokenRefreshSerializer(data={"refresh": refresh})
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, InvalidToken):
            response = Response({"detail": "Session expired."}, status=status.HTTP_401_UNAUTHORIZED)
            clear_auth_cookies(response)
            return response
        response = Response({"detail": "Refreshed."})
        set_auth_cookies(response, access=serializer.validated_data["access"],
                         refresh=serializer.validated_data.get("refresh"))
        return response


class WebLogoutView(_CsrfProtectedPost):
    def post(self, request):
        refresh = request.COOKIES.get(REFRESH_COOKIE)
        if refresh:
            try:
                RefreshToken(refresh).blacklist()
            except TokenError:
                pass  # already invalid: nothing to revoke
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        return response


class WebSessionView(APIView):
    """Uses the default authentication (cookie or header)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response(
            {"id": user.pk, "email": user.email, "first_name": user.first_name, "last_name": user.last_name}
        )
