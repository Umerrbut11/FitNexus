from django.apps import AppConfig


class WorkoutsConfig(AppConfig):
    """
    Application configuration for the 'workouts' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.workouts"
    verbose_name = "Workouts"
