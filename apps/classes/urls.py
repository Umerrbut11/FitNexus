from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.classes.views import (
    CalendarView,
    ClassScheduleViewSet,
    ClassSessionViewSet,
    ClassTypeViewSet,
    UpcomingClassesView,
)

router = DefaultRouter()
router.register("types", ClassTypeViewSet, basename="class-type")
router.register("schedules", ClassScheduleViewSet, basename="class-schedule")
router.register("sessions", ClassSessionViewSet, basename="class-session")

urlpatterns = [
    path("calendar/", CalendarView.as_view(), name="class-calendar"),
    path("upcoming/", UpcomingClassesView.as_view(), name="class-upcoming"),
    path("", include(router.urls)),
]
