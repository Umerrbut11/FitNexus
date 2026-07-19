from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """
    Application configuration for the 'accounts' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    verbose_name = "Accounts"
