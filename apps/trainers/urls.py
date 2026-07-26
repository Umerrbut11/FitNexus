"""
URL routing for the Trainers API.

Mirrors the Attendance API's routing style exactly: a single
DefaultRouter registering each ViewSet at a flat, non-nested endpoint.
No custom actions — CRUD only, via the router's default routes.
"""

from rest_framework.routers import DefaultRouter

from apps.trainers.views import (
    CertificationViewSet,
    TrainerAvailabilityViewSet,
    TrainerViewSet,
)

router = DefaultRouter()
router.register("trainers", TrainerViewSet, basename="trainer")
router.register("certifications", CertificationViewSet, basename="certification")
router.register("trainer-availability", TrainerAvailabilityViewSet, basename="trainer-availability")

urlpatterns = router.urls