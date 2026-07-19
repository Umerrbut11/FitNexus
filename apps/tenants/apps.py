from django.apps import AppConfig


class TenantsConfig(AppConfig):
    """
    Application configuration for the 'tenants' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.tenants"
    verbose_name = "Tenants"
