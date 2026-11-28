"""Scheduled jobs: expiry, reminders (once only), and sending e-mails."""

from datetime import date, time, timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings

from apps.accounts.models import GymMembership, User
from apps.bookings.models import Booking
from apps.classes.models import ClassSession, ClassType
from apps.memberships.models import Membership, MembershipPlan, Payment
from apps.notifications.jobs import run_daily_jobs, send_pending_emails
from apps.notifications.models import Notification, NotificationDelivery, NotificationPreference
from apps.tenants.models import Gym

TODAY = date(2026, 12, 1)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class DailyJobsTests(TestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.owner = User.objects.create_user(username="o", email="o@example.com", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.plan = MembershipPlan.objects.create(gym=self.gym, name="Monthly", price="5000", billing_interval="monthly",
                                                  duration_days=30)

    def member(self, name, end, status="active"):
        u = User.objects.create_user(username=name, email=f"{name}@example.com", password="x", first_name=name)
        GymMembership.objects.create(gym=self.gym, user=u, role="member")
        m = Membership.objects.create(gym=self.gym, user=u, plan=self.plan, status=status,
                                      start_date=end - timedelta(days=30), end_date=end)
        return u, m

    def notes(self, user, event):
        return Notification.objects.filter(recipient=user, event_type=event)

    def test_expired_memberships_are_marked_and_member_told_once(self):
        u, m = self.member("ended", TODAY - timedelta(days=1))
        result = run_daily_jobs(TODAY)
        m.refresh_from_db()
        self.assertEqual(m.status, "expired")
        self.assertEqual(result["memberships_expired"], 1)
        self.assertEqual(self.notes(u, "membership_expired").count(), 1)
        run_daily_jobs(TODAY)
        self.assertEqual(self.notes(u, "membership_expired").count(), 1)

    def test_expiry_reminders_at_7_3_1_days_once_each(self):
        users = {d: self.member(f"d{d}", TODAY + timedelta(days=d))[0] for d in (7, 3, 1, 5)}
        run_daily_jobs(TODAY)
        run_daily_jobs(TODAY)
        for d in (7, 3, 1):
            self.assertEqual(self.notes(users[d], "membership_expiring").count(), 1, d)
        self.assertEqual(self.notes(users[5], "membership_expiring").count(), 0)
        self.assertIn("1 day", self.notes(users[1], "membership_expiring").first().title)

    def test_booking_reminder_for_tomorrow_only_and_not_cancelled(self):
        u, _ = self.member("booker", TODAY + timedelta(days=20))
        ct = ClassType.objects.create(gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=10)

        def session(day, start, status="scheduled"):
            return ClassSession.objects.create(gym=self.gym, class_type=ct, instructor=self.owner, date=day,
                                               start_time=start, end_time=time(start.hour + 1), capacity=10, status=status)

        Booking.objects.create(gym=self.gym, user=u, session=session(TODAY + timedelta(days=1), time(7)))
        Booking.objects.create(gym=self.gym, user=u, session=session(TODAY + timedelta(days=2), time(7)))
        Booking.objects.create(gym=self.gym, user=u, session=session(TODAY + timedelta(days=1), time(9), "cancelled"))
        run_daily_jobs(TODAY)
        run_daily_jobs(TODAY)
        reminders = self.notes(u, "booking_reminder")
        self.assertEqual(reminders.count(), 1)
        self.assertIn("07:00", reminders.first().title)

    def test_overdue_bill_reminder_once(self):
        u, m = self.member("payer", TODAY + timedelta(days=20))
        Payment.objects.create(gym=self.gym, membership=m, amount_due="5000", due_date=TODAY - timedelta(days=2))
        Payment.objects.create(gym=self.gym, membership=m, amount_due="5000", due_date=TODAY + timedelta(days=2))
        run_daily_jobs(TODAY)
        run_daily_jobs(TODAY)
        self.assertEqual(self.notes(u, "payment_due").count(), 1)

    def test_reminders_create_email_deliveries_and_respect_preferences(self):
        u, _ = self.member("emailer", TODAY + timedelta(days=3))
        quiet, _ = self.member("quiet", TODAY + timedelta(days=3))
        NotificationPreference.objects.create(gym=self.gym, user=quiet, email_enabled=False)
        run_daily_jobs(TODAY)
        self.assertTrue(NotificationDelivery.objects.filter(notification__recipient=u, channel="email").exists())
        self.assertFalse(NotificationDelivery.objects.filter(notification__recipient=quiet, channel="email").exists())

    def test_send_pending_emails_sends_and_marks_delivered(self):
        u, _ = self.member("emailer", TODAY + timedelta(days=3))
        run_daily_jobs(TODAY)
        result = send_pending_emails()
        self.assertEqual(result["sent"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["emailer@example.com"])
        self.assertIn("Ironclad", mail.outbox[0].subject)
        self.assertIn("/app/payments/", mail.outbox[0].body)
        self.assertEqual(send_pending_emails()["sent"], 0)  # not sent twice
        self.assertEqual(NotificationDelivery.objects.get(channel="email").status, "delivered")

    def test_mail_errors_are_recorded_and_retried_then_failed(self):
        self.member("emailer", TODAY + timedelta(days=3))
        run_daily_jobs(TODAY)
        with mock.patch("apps.notifications.jobs.send_mail", side_effect=OSError("SMTP down")):
            for _ in range(3):
                self.assertEqual(send_pending_emails()["failed"], 1)
        delivery = NotificationDelivery.objects.get(channel="email")
        self.assertEqual((delivery.status, delivery.attempt_count), ("failed", 3))
        self.assertIn("SMTP down", delivery.error_message)
        self.assertEqual(send_pending_emails(), {"sent": 0, "failed": 0})

    def test_commands_run(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("run_daily_jobs", stdout=out)
        call_command("send_pending_emails", stdout=out)
        self.assertIn("memberships expired", out.getvalue())
        self.assertIn("sent:", out.getvalue())
