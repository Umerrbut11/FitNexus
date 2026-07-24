"""
Root URL configuration.

API routes are versioned under /api/v1/ from day one.
Each domain app registers its own URLs here as features are implemented.
"""

from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
)


def health_check(request):
    """
    Simple liveness endpoint.

    Used by Docker/load balancers to verify
    the Django process is running.
    """
    return JsonResponse(
        {
            "status": "ok",
            "service": "fitnexus",
        }
    )


def home(request):
    """
    Root endpoint for quick project verification.
    """
    return JsonResponse(
        {
            "project": "FitNexus",
            "message": "API is running",
            "version": "v1",
        }
    )


# Version 1 API routes
api_v1_patterns = [
    # API documentation
    path(
        "schema/",
        SpectacularAPIView.as_view(),
        name="schema",
    ),
    path(
        "docs/",
        SpectacularSwaggerView.as_view(url_name="v1:schema"),
        name="docs",
    ),

    # Authentication routes
    path(
        "accounts/",
        include("apps.accounts.urls"),
    ),

    # Memberships API
    path(
        "memberships/",
        include("apps.memberships.urls"),
    ),

    # Classes API
    path(
        "classes/",
        include("apps.classes.urls"),
    ),
    path(
        "attendance/",
        include("apps.attendance.urls"),
    ),
    # Future apps
    # path("tenants/", include("apps.tenants.urls")),
]


urlpatterns = [
    # Root check
    path(
        "",
        home,
        name="home",
    ),

    # Django admin
    path(
        "admin/",
        admin.site.urls,
    ),

    # Health check
    path(
        "health/",
        health_check,
        name="health-check",
    ),

    # API v1
    path(
        "api/v1/",
        include(
            (
                api_v1_patterns,
                "api",
            ),
            namespace="v1",
        ),
    ),
]