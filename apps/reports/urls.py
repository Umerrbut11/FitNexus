"""
URL routing for the Reports API.

Mirrors the project-wide routing style exactly: a single DefaultRouter
registering the ViewSet at a flat, non-nested endpoint. No custom
actions — GET/POST/DELETE only, via the router's default routes
(PUT/PATCH are excluded at the ViewSet level, not here).
"""

from rest_framework.routers import DefaultRouter

from apps.reports.views import GeneratedReportViewSet

router = DefaultRouter()
router.register("reports", GeneratedReportViewSet, basename="report")

urlpatterns = router.urls
