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

Tenant context is resolved here only. JWT authentication and tenant
membership authorization deliberately remain in DRF's authentication
and permission layers.
"""

import ipaddress
import uuid

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import Http404, HttpRequest, HttpResponse

from apps.tenants.models import Gym


class TenantMiddleware:
    """
    Resolves `request.tenant` once per request.

    Resolves tenant context without authenticating or authorizing the
    requesting user.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.tenant = self._resolve_tenant(request)
        response = self.get_response(request)
        return response

    def _resolve_tenant(self, request: HttpRequest):
        """
        Resolves the active Gym (tenant) for this request.

        Resolution order:
          1. Subdomain, parsed from `request.get_host()` and looked up
             via `Gym.objects.get(slug=subdomain)`.
          2. The `X-Tenant-ID` header, for API/mobile clients without
             a meaningful subdomain.

        If both are present and disagree, raises `SuspiciousOperation`
        rather than silently preferring one. Raises `Http404` if
        either identifies a gym that doesn't exist, and
        `PermissionDenied` if the resolved gym is inactive. Returns
        `None` when neither signal is present — callers (permissions,
        views) are responsible for rejecting an unresolved tenant
        where one is required.

        Row-Level Security enforcement and per-user membership
        validation against the resolved gym are handled downstream in
        DRF's authentication/permission layers, not here — this
        method only answers "which gym is this request for".
        """
        subdomain = self._get_subdomain(request)
        subdomain_tenant = self._get_gym_by_slug(subdomain) if subdomain else None

        tenant_id = request.headers.get("X-Tenant-ID")
        header_tenant = self._get_gym_by_id(tenant_id) if tenant_id else None

        if subdomain_tenant and header_tenant and subdomain_tenant.pk != header_tenant.pk:
            raise SuspiciousOperation("X-Tenant-ID conflicts with the tenant subdomain.")

        tenant = subdomain_tenant or header_tenant
        if tenant is not None and not tenant.is_active:
            raise PermissionDenied("This tenant is inactive.")
        return tenant


    @staticmethod
    def _get_subdomain(request: HttpRequest) -> str | None:
        hostname = request.get_host().split(":", 1)[0].rstrip(".").lower()
        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            pass
        else:
            return None

        labels = hostname.split(".")
        if len(labels) < 2:
            return None
        return labels[0]

    @staticmethod
    def _get_gym_by_slug(slug: str) -> Gym:
        try:
            return Gym.objects.get(slug=slug)
        except Gym.DoesNotExist as exc:
            raise Http404("Tenant not found.") from exc

    @staticmethod
    def _get_gym_by_id(tenant_id: str) -> Gym:
        try:
            tenant_uuid = uuid.UUID(tenant_id)
        except (TypeError, ValueError, AttributeError) as exc:
            raise SuspiciousOperation("X-Tenant-ID must be a valid UUID.") from exc

        try:
            return Gym.objects.get(pk=tenant_uuid)
        except Gym.DoesNotExist as exc:
            raise Http404("Tenant not found.") from exc

def get_current_tenant(request: HttpRequest):
    """
    Convenience accessor for views/services that only have access to
    `request`, keeping tenant access consistent and greppable across
    the codebase rather than reaching into `request.tenant` ad hoc.
    """
    return getattr(request, "tenant", None)
