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

    # Attendance API
    path(
        "attendance/",
        include("apps.attendance.urls"),
    ),

    # Trainers API
    # Uses an empty prefix because apps.trainers.urls already registers
    # its own top-level paths (trainers/, certifications/,
    # trainer-availability/) on its router — prefixing with "trainers/"
    # here would double-nest them (e.g. /api/v1/trainers/trainers/).
    path(
        "",
        include("apps.trainers.urls"),
    ),

    # Bookings API
    # Empty prefix, same reasoning as Trainers above: apps.bookings.urls
    # already registers its own top-level "bookings/" path on its router.
    path(
        "",
        include("apps.bookings.urls"),
    ),

    # Workouts API
    # Empty prefix, same reasoning as Trainers/Bookings above: apps.workouts.urls
    # already registers its own top-level paths on its router.
    path(
        "",
        include("apps.workouts.urls"),
    ),

    # Analytics API
    # Empty prefix; apps.analytics.urls already declares full paths
    # (analytics/memberships/, analytics/revenue/, etc.) directly,
    # since it uses plain path() entries rather than a router.
    path(
        "",
        include("apps.analytics.urls"),
    ),

    # Reports API
    # Empty prefix, same reasoning as every prior addition above.
    path(
        "",
        include("apps.reports.urls"),
    ),

    # Notifications API
    # Empty prefix, same reasoning as every prior addition above.
    path(
        "",
        include("apps.notifications.urls"),
    ),

    # Payments API
    # Empty prefix, same reasoning as every prior addition above.
    path(
        "",
        include("apps.payments.urls"),
    ),

    # Dashboard API
    # Empty prefix, same reasoning as every prior addition above.
    path(
        "",
        include("apps.dashboard.urls"),
    ),

    # Tenant Management API
    path(
        "tenants/",
        include("apps.tenants.urls"),
    ),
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