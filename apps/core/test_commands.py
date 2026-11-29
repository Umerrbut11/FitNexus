"""Management commands and Celery task wrappers."""

from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, Payment
from apps.tenants.models import Gym


class SeedDemoTests(TestCase):
    @override_settings(DEBUG=True)
    def test_creates_demo_gym_with_every_role_and_paid_bills(self):
        out = StringIO()
        call_command("seed_demo", "--password", "Seed-Strong-2026!", stdout=out)
        gym = Gym.objects.get(slug="demo-gym")
        self.assertIn(str(gym.id), out.getvalue())
        roles = set(GymMembership.objects.filter(gym=gym).values_list("role", flat=True))
        self.assertEqual(roles, {"owner", "manager", "front_desk", "trainer", "member"})
        self.assertTrue(User.objects.get(email="owner@demo-gym.pk").check_password("Seed-Strong-2026!"))
        self.assertEqual(Membership.objects.filter(gym=gym).count(), 5)
        self.assertEqual(Payment.objects.filter(gym=gym, status="paid").count(), 3)
        self.assertEqual(gym.timezone, "Asia/Karachi")

    @override_settings(DEBUG=True)
    def test_history_adds_past_check_ins_and_payments(self):
        from apps.attendance.models import CheckIn
        from apps.memberships.models import Transaction

        call_command("seed_demo", "--password", "Seed-Strong-2026!", "--history", stdout=StringIO())
        gym = Gym.objects.get(slug="demo-gym")
        self.assertGreater(CheckIn.objects.filter(gym=gym, booking__isnull=True).count(), 40)
        oldest = Transaction.objects.filter(gym=gym).order_by("processed_at").first()
        self.assertLess(oldest.processed_at.date(), Payment.objects.filter(gym=gym).order_by("-due_date").first().due_date)

    @override_settings(DEBUG=True)
    def test_refuses_weak_password_and_second_run(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", "--password", "12345678", stdout=StringIO())
        call_command("seed_demo", "--password", "Seed-Strong-2026!", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command("seed_demo", "--password", "Seed-Strong-2026!", stdout=StringIO())

    @override_settings(DEBUG=False)
    def test_never_runs_on_a_live_server(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", "--password", "Seed-Strong-2026!", stdout=StringIO())
        self.assertFalse(Gym.objects.exists())


class CeleryTaskTests(TestCase):
    def test_tasks_call_the_jobs(self):
        from apps.notifications.tasks import run_daily_jobs_task, send_pending_emails_task

        self.assertEqual(set(run_daily_jobs_task()), {"memberships_expired", "expiry_reminders", "booking_reminders",
                                                       "overdue_payment_reminders"})
        self.assertEqual(send_pending_emails_task(), {"sent": 0, "failed": 0})
        self.assertEqual(run_daily_jobs_task.name, "notifications.run_daily_jobs")
