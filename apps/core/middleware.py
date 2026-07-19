"""
Tenant resolution middleware.

Resolves the active Gym (tenant) for every incoming request and
attaches it to `request.tenant`. This is the single source of truth
for "which gym is this request for" — nothing downstream should
re-derive it independently.

Resolution order:
  1. Subdomain (e.g. `ironclad.fitnexus.com` -> Gym(slug="ironclad"))
     — used by the server-rendered Bootstrap dashboard.
  2. `X-Tenant-ID` header — used by API/mobile clients, validated
     against the authenticated user's active gym memberships.

Full tenant-model wiring (Gym lookup, membership validation) is
implemented in Phase 5 (Multi-Tenant Foundation) once the `tenants`
and `accounts` models exist. This file establishes the middleware
contract and request lifecycle now so later phases only fill in
lookups, not restructure the request pipeline.
"""

from django.http import HttpRequest, HttpResponse


class TenantMiddleware:
    """
    Resolves `request.tenant` once per request.

    Placed after AuthenticationMiddleware in the middleware stack so
    that, when resolving via `X-Tenant-ID`, `request.user` is already
    available for membership validation.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.tenant = self._resolve_tenant(request)
        response = self.get_response(request)
        return response

    def _resolve_tenant(self, request: HttpRequest):
        """
        Placeholder resolution contract for Phase 2.

        Real implementation (Phase 5) will:
          - Parse the subdomain from `request.get_host()`.
          - Look up `Gym.objects.get(slug=subdomain)`.
          - Fall back to the `X-Tenant-ID` header for API clients.
          - Validate the resolved gym against `request.user`'s active
            `GymMembership` records when authenticated.
          - Set the PostgreSQL session variable consumed by Row-Level
            Security policies (`SET LOCAL app.current_gym_id = ...`).
          - Raise a clear 404/400 on an unresolved or unauthorized
            tenant rather than silently defaulting to `None`.

        Returns `None` for now — deliberately inert until Phase 5.
        """
        return None


def get_current_tenant(request: HttpRequest):
    """
    Convenience accessor for views/services that only have access to
    `request`, keeping tenant access consistent and greppable across
    the codebase rather than reaching into `request.tenant` ad hoc.
    """
    return getattr(request, "tenant", None)
