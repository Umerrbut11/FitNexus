from django.core.management.base import BaseCommand

from apps.notifications.jobs import send_pending_emails


class Command(BaseCommand):
    help = "Send notification e-mails that are waiting (run every few minutes)."

    def handle(self, *args, **options):
        result = send_pending_emails()
        self.stdout.write(self.style.SUCCESS(f"sent: {result['sent']}, failed: {result['failed']}"))
