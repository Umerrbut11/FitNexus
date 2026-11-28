"""Celery tasks; the schedule is CELERY_BEAT_SCHEDULE in config/settings/base.py."""

from celery import shared_task

from apps.notifications.jobs import run_daily_jobs, send_pending_emails


@shared_task(name="notifications.run_daily_jobs")
def run_daily_jobs_task():
    return run_daily_jobs()


@shared_task(name="notifications.send_pending_emails")
def send_pending_emails_task():
    return send_pending_emails()
