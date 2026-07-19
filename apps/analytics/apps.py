from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    """
    Application configuration for the 'analytics' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.analytics"
    verbose_name = "Analytics"
