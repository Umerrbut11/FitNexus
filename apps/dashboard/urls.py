"""
URL routing for the Dashboard API.

Plain path() entries, not a router — matches Analytics' own precedent
exactly (no CRUD resource exists here, every endpoint is a single
read-only GET).
"""

from django.urls import path

from apps.dashboard.views import BusinessDashboardView, MemberDashboardView, TrainerDashboardView

urlpatterns = [
    path("dashboard/business/", BusinessDashboardView.as_view(), name="dashboard-business"),
    path("dashboard/trainer/", TrainerDashboardView.as_view(), name="dashboard-trainer"),
    path("dashboard/member/", MemberDashboardView.as_view(), name="dashboard-member"),
]
