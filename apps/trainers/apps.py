from django.apps import AppConfig


class TrainersConfig(AppConfig):
    """
    Application configuration for the 'trainers' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.trainers"
    verbose_name = "Trainers"
