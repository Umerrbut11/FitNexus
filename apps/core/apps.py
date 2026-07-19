from django.apps import AppConfig


class CoreConfig(AppConfig):
    """
    Application configuration for the 'core' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core"
