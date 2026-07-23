from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.classes.views import ClassScheduleViewSet, ClassSessionViewSet, ClassTypeViewSet

router = DefaultRouter()
router.register("types", ClassTypeViewSet, basename="class-type")
router.register("schedules", ClassScheduleViewSet, basename="class-schedule")
router.register("sessions", ClassSessionViewSet, basename="class-session")

urlpatterns = [
    path("", include(router.urls)),
]
