"""
URL routing for the Analytics API.

Uses plain `path()` entries, not a DefaultRouter — every other app in
this project registers a router because it exposes a CRUD resource
collection. Analytics has no resources, only read-only computed
endpoints (one GET each), so a router here would register
list/create/retrieve/update/destroy actions that don't exist and can
never be called — the unnecessary abstraction the approved
architecture explicitly asks to avoid.
"""

from django.urls import path

from apps.analytics.views import (
    AttendanceAnalyticsView,
    BookingAnalyticsView,
    ClassAnalyticsView,
    MembershipAnalyticsView,
    RevenueAnalyticsView,
    TrainerAnalyticsView,
    WorkoutAnalyticsView,
)

urlpatterns = [
    path("analytics/memberships/", MembershipAnalyticsView.as_view(), name="analytics-memberships"),
    path("analytics/revenue/", RevenueAnalyticsView.as_view(), name="analytics-revenue"),
    path("analytics/attendance/", AttendanceAnalyticsView.as_view(), name="analytics-attendance"),
    path("analytics/classes/", ClassAnalyticsView.as_view(), name="analytics-classes"),
    path("analytics/bookings/", BookingAnalyticsView.as_view(), name="analytics-bookings"),
    path("analytics/trainers/", TrainerAnalyticsView.as_view(), name="analytics-trainers"),
    path("analytics/workouts/", WorkoutAnalyticsView.as_view(), name="analytics-workouts"),
]
