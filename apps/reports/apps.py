from django.apps import AppConfig


class ReportsConfig(AppConfig):
    """
    Application configuration for the 'reports' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.reports"
    verbose_name = "Reports"
