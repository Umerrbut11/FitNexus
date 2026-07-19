"""
Root URL configuration.

API routes are versioned under /api/v1/ from day one. Each domain
app owns its own urls.py and is included here as it comes online in
later phases — no app currently exposes routes, so only the
platform-level admin and a health-check endpoint are wired up now.
"""

from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health_check(request):
    """
    Minimal liveness endpoint for load balancers / container
    orchestration. Deliberately has no dependencies (no DB/cache
    hit) so it reflects process liveness, not downstream health.
    """
    return JsonResponse({"status": "ok", "service": "fitnexus"})


api_v1_patterns = [
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="v1:schema"), name="docs"),
    path("accounts/", include("apps.accounts.urls")),
    # Further domain app API routes are added here as later milestones
    # implement them, e.g.:
    # path("tenants/", include("apps.tenants.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health-check"),
    path("api/v1/", include((api_v1_patterns, "api"), namespace="v1")),
]
