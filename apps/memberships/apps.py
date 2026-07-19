from django.apps import AppConfig


class MembershipsConfig(AppConfig):
    """
    Application configuration for the 'memberships' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.memberships"
    verbose_name = "Memberships"
