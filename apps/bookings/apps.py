from django.apps import AppConfig


class BookingsConfig(AppConfig):
    """
    Application configuration for the 'bookings' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.bookings"
    verbose_name = "Bookings"
