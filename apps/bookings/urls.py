"""
URL routing for the Bookings API.

Mirrors the project-wide routing style exactly: a single
DefaultRouter registering the ViewSet at a flat, non-nested endpoint.
No custom actions — CRUD only, via the router's default routes.
"""

from rest_framework.routers import DefaultRouter

from apps.bookings.views import BookingViewSet

router = DefaultRouter()
router.register("bookings", BookingViewSet, basename="booking")

urlpatterns = router.urls
