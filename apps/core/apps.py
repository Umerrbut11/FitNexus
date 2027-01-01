from django.apps import AppConfig


class CoreConfig(AppConfig):
    """
    Application configuration for the 'core' domain module.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core"

    def ready(self):
        # Built-in error tracking (apps/core/error_log.py): count crashes of requests and tasks.
        from celery.signals import task_failure
        from django.core.signals import got_request_exception

        from apps.core.error_log import on_request_exception, on_task_failure

        got_request_exception.connect(on_request_exception, dispatch_uid="fitnexus-error-log")
        task_failure.connect(on_task_failure, weak=False, dispatch_uid="fitnexus-error-log-task")
