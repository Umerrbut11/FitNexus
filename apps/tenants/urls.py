"""
URL routing for Tenant Management and Gym Onboarding API.
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.tenants.staff import GymStaffDetailView, GymStaffView
from apps.tenants.views import GymOnboardingView, GymProfileView, GymViewSet

router = DefaultRouter()
router.register("gyms", GymViewSet, basename="gym")

urlpatterns = [
    path("onboard/", GymOnboardingView.as_view(), name="tenant-onboard"),
    path("me/", GymProfileView.as_view(), name="tenant-me"),
    path("staff/", GymStaffView.as_view(), name="tenant-staff"),
    path("staff/<uuid:pk>/", GymStaffDetailView.as_view(), name="tenant-staff-detail"),
    path("", include(router.urls)),
]
