from django.apps import AppConfig


class AttendanceConfig(AppConfig):
    """
    Application configuration for the 'attendance' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.attendance"
    verbose_name = "Attendance"
