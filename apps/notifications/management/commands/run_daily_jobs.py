from django.core.management.base import BaseCommand

from apps.notifications.jobs import run_daily_jobs


class Command(BaseCommand):
    help = "Expire ended memberships and send membership, class and payment reminders (run once a day)."

    def handle(self, *args, **options):
        result = run_daily_jobs()
        self.stdout.write(self.style.SUCCESS(", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in result.items())))
