"""
Secure cookie login for the FitNexus web app (security review 2026-11-28).

Before: the browser kept the JWT access and refresh tokens in sessionStorage,
where any injected script (XSS) could read and steal them.

Now the web app logs in through /api/v1/accounts/web/... and the tokens live in
HttpOnly cookies that JavaScript cannot read:
  * fn_access  — short-lived access token, sent with every request to the site.
  * fn_refresh — refresh token, sent ONLY to the web refresh/logout endpoints.

Because a browser sends cookies automatically, every request authenticated by
a cookie must also pass Django's CSRF check (header X-CSRFToken matching the
csrftoken cookie). Requests with an `Authorization: Bearer` header (mobile and
API clients) work exactly as before and need no CSRF token.
"""

from __future__ import annotations

from django.conf import settings
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework_simplejwt.authentication import JWTAuthentication

ACCESS_COOKIE = "fn_access"
REFRESH_COOKIE = "fn_refresh"
REFRESH_COOKIE_PATH = "/api/v1/accounts/web/"


def enforce_csrf(request) -> None:
    """Same CSRF check DRF's SessionAuthentication uses."""

    def dummy_get_response(_request):  # pragma: no cover - never called
        return None

    check = CSRFCheck(dummy_get_response)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise exceptions.PermissionDenied(f"CSRF Failed: {reason}")


def cookie_secure() -> bool:
    return bool(getattr(settings, "AUTH_COOKIE_SECURE", not settings.DEBUG))


def set_auth_cookies(response, *, access: str, refresh: str | None = None) -> None:
    jwt = settings.SIMPLE_JWT
    response.set_cookie(
        ACCESS_COOKIE,
        access,
        max_age=int(jwt["ACCESS_TOKEN_LIFETIME"].total_seconds()),
        path="/",
        secure=cookie_secure(),
        httponly=True,
        samesite="Lax",
    )
    if refresh:
        response.set_cookie(
            REFRESH_COOKIE,
            refresh,
            max_age=int(jwt["REFRESH_TOKEN_LIFETIME"].total_seconds()),
            path=REFRESH_COOKIE_PATH,
            secure=cookie_secure(),
            httponly=True,
            samesite="Strict",
        )


def clear_auth_cookies(response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/", samesite="Lax")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, samesite="Strict")


class CookieJWTAuthentication(JWTAuthentication):
    """
    1. `Authorization: Bearer <token>` header -> normal SimpleJWT behaviour.
    2. Otherwise the fn_access cookie -> same token checks, plus CSRF.
    """

    def authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            return super().authenticate(request)

        raw_token = request.COOKIES.get(ACCESS_COOKIE)
        if not raw_token:
            return None
        validated_token = self.get_validated_token(raw_token.encode())
        user = self.get_user(validated_token)
        enforce_csrf(request)
        return user, validated_token

    def authenticate_header(self, request):
        # Keep 401 (not 403) for a missing / expired token so the web app knows
        # to refresh, exactly as with the header.
        return super().authenticate_header(request)
