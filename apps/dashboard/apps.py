from django.apps import AppConfig


class DashboardConfig(AppConfig):
    """
    Application configuration for the 'dashboard' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dashboard"
    verbose_name = "Dashboard"
