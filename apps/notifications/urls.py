"""
URL routing for the Notifications API.

Mirrors the project-wide routing style exactly: a single DefaultRouter
registering both ViewSets at flat, non-nested endpoints.
"""

from rest_framework.routers import DefaultRouter

from apps.notifications.views import NotificationPreferenceViewSet, NotificationViewSet

router = DefaultRouter()
router.register("notifications", NotificationViewSet, basename="notification")
router.register("notification-preferences", NotificationPreferenceViewSet, basename="notificationpreference")

urlpatterns = router.urls
