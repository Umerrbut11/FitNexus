from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    """
    Application configuration for the 'payments' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.payments"
    verbose_name = "Payments"
