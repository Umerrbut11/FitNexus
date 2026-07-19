"""
Celery application entry point.

Run the worker with:
    celery -A config worker -l info

Run the beat scheduler (for periodic tasks — membership expiry
reminders, waitlist promotions, scheduled notifications) with:
    celery -A config beat -l info

Tasks live in each domain app's `tasks.py` (added as phases implement
them) and are auto-discovered via `autodiscover_tasks()` below — no
central task registry to maintain.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("fitnexus")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@app.task(bind=True)
def debug_task(self):
    """Sanity-check task to confirm the worker is wired up correctly."""
    print(f"Request: {self.request!r}")
