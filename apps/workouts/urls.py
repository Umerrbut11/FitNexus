"""
URL routing for the Workouts API.

Mirrors the project-wide routing style exactly: a single DefaultRouter
registering each ViewSet at a flat, non-nested endpoint. No custom
actions — CRUD only, via the router's default routes.
"""

from rest_framework.routers import DefaultRouter

from apps.workouts.views import ExerciseViewSet, WorkoutPlanExerciseViewSet, WorkoutPlanViewSet

router = DefaultRouter()
router.register("exercises", ExerciseViewSet, basename="exercise")
router.register("workout-plans", WorkoutPlanViewSet, basename="workoutplan")
router.register("workout-plan-exercises", WorkoutPlanExerciseViewSet, basename="workoutplanexercise")

urlpatterns = router.urls
