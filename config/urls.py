"""
Root URL configuration.

API routes are versioned under /api/v1/ from day one.
The server-rendered web application is kept separate from the API:
  /login/ -> JWT login page
  /app/   -> authenticated application shell
"""

from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
)

from apps.accounts.password_reset import (
    ChooseNewPasswordView,
    RequestResetView,
    ResetCompleteView,
    ResetSentView,
)
from apps.accounts.web_views import LoginPageView, SignupPageView
from apps.core.admin_guard import install as install_admin_guard
from apps.core.error_views import ErrorEventsView
from apps.core.features import FeaturesView
from apps.core.views import (
    app_shell,
    attendance_page,
    bookings_page,
    classes_page,
    memberships_page,
    notifications_page,
    reports_page,
    settings_page,
    team_page,
    trainers_page,
    workouts_page,
)
from apps.memberships.web_views import members_page
from apps.payments.gateway_views import payment_result_page
from apps.payments.web_views import payments_page


# Must run before admin.site.urls is built below (it captures the login view).
install_admin_guard()


def health_check(request):
    """Simple liveness endpoint."""
    return JsonResponse(
        {
            "status": "ok",
            "service": "fitnexus",
        }
    )


def home(request):
    """Root endpoint for quick project verification."""
    return JsonResponse(
        {
            "project": "FitNexus",
            "message": "API is running",
            "version": "v1",
        }
    )


# Version 1 API routes
api_v1_patterns = [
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

    # Built-in error tracking (owner only, checklist 2027-01-02).
    path("errors/", ErrorEventsView.as_view(), name="error-events"),
    path("features/", FeaturesView.as_view(), name="features"),

    # Authentication API remains unchanged.
    path(
        "accounts/",
        include("apps.accounts.urls"),
    ),

    path(
        "memberships/",
        include("apps.memberships.urls"),
    ),
    path(
        "members/",
        include("apps.memberships.member_urls"),
    ),
    path(
        "classes/",
        include("apps.classes.urls"),
    ),
    path(
        "attendance/",
        include("apps.attendance.urls"),
    ),
    path(
        "",
        include("apps.trainers.urls"),
    ),
    path(
        "",
        include("apps.bookings.urls"),
    ),
    path(
        "",
        include("apps.workouts.urls"),
    ),
    path(
        "",
        include("apps.analytics.urls"),
    ),
    path(
        "",
        include("apps.reports.urls"),
    ),
    path(
        "",
        include("apps.notifications.urls"),
    ),
    path(
        "",
        include("apps.payments.urls"),
    ),
    path(
        "",
        include("apps.dashboard.urls"),
    ),
    path(
        "tenants/",
        include("apps.tenants.urls"),
    ),
]


urlpatterns = [
    # Existing API verification endpoint remains unchanged.
    path(
        "",
        home,
        name="home",
    ),

    # Web authentication page.
    path(
        "login/",
        LoginPageView.as_view(),
        name="web-login",
    ),

    path("signup/", SignupPageView.as_view(), name="web-signup"),

    # Forgot password (apps/accounts/password_reset.py).
    path("password-reset/", RequestResetView.as_view(), name="password-reset"),
    path("password-reset/sent/", ResetSentView.as_view(), name="password-reset-sent"),
    path("password-reset/<uidb64>/<token>/", ChooseNewPasswordView.as_view(), name="password-reset-choose"),
    path("password-reset/complete/", ResetCompleteView.as_view(), name="password-reset-complete"),

    # Authenticated web application shell.
    path(
        "app/",
        app_shell,
        name="app-shell",
    ),
    path(
        "app/members/",
        members_page,
        name="members-page",
    ),

    path(
        "app/payments/",
        payments_page,
        name="payments-page",
    ),
    path("app/trainers/", trainers_page, name="trainers-page"),
    path("app/classes/", classes_page, name="classes-page"),
    path("app/bookings/", bookings_page, name="bookings-page"),
    path("app/attendance/", attendance_page, name="attendance-page"),
    path("app/memberships/", memberships_page, name="memberships-page"),
    path("app/reports/", reports_page, name="reports-page"),
    path("app/notifications/", notifications_page, name="notifications-page"),
    path("app/team/", team_page, name="team-page"),
    path("app/settings/", settings_page, name="settings-page"),
    path("app/workouts/", workouts_page, name="workouts-page"),

    # Where JazzCash / Easypaisa customers land after paying.
    path(
        "payments/result/",
        payment_result_page,
        name="payment-result",
    ),

    # Django admin.
    path(
        settings.ADMIN_URL,  # set ADMIN_URL in .env to move the admin to a secret path
        admin.site.urls,
    ),

    # Health check.
    path(
        "health/",
        health_check,
        name="health-check",
    ),

    # API v1.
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
