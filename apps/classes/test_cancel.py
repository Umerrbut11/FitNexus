"""Cancelling a class (or stopping a weekly class) cancels bookings and tells members."""

from datetime import time, timedelta

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.bookings.models import Booking
from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.notifications.models import Notification
from apps.tenants.models import Gym


class CancelClassTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.owner = User.objects.create_user(username="o", email="o@example.com", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.member = User.objects.create_user(username="m", email="m@example.com", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.ct = ClassType.objects.create(gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=10)
        self.today = timezone.localdate()
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")

    def session(self, day, schedule=None):
        return ClassSession.objects.create(gym=self.gym, class_type=self.ct, instructor=self.owner, date=day,
                                           start_time=time(7), end_time=time(8), capacity=10, schedule=schedule)

    def test_cancelling_a_session_cancels_bookings_and_notifies(self):
        s = self.session(self.today + timedelta(days=2))
        b = Booking.objects.create(gym=self.gym, user=self.member, session=s)
        r = self.client.patch(f"/api/v1/classes/sessions/{s.id}/", {"status": "cancelled"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        b.refresh_from_db()
        self.assertEqual(b.status, "cancelled")
        self.assertIsNotNone(b.cancelled_at)
        note = Notification.objects.get(recipient=self.member, event_type="class_cancelled")
        self.assertIn("Yoga", note.title)

    def test_editing_a_session_does_not_touch_bookings(self):
        s = self.session(self.today + timedelta(days=2))
        b = Booking.objects.create(gym=self.gym, user=self.member, session=s)
        r = self.client.patch(f"/api/v1/classes/sessions/{s.id}/", {"location": "Studio B", "capacity": 12}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        b.refresh_from_db()
        self.assertEqual(b.status, "confirmed")
        self.assertFalse(Notification.objects.filter(event_type="class_cancelled").exists())

    def test_stopping_a_weekly_class(self):
        sched = ClassSchedule.objects.create(
            gym=self.gym, class_type=self.ct, instructor=self.owner, day_of_week=self.today.weekday(),
            start_time=time(7), duration_minutes=60, capacity=10, recurrence_start_date=self.today - timedelta(days=14),
        )
        past = self.session(self.today - timedelta(days=7), schedule=sched)
        future = self.session(self.today + timedelta(days=7), schedule=sched)
        b = Booking.objects.create(gym=self.gym, user=self.member, session=future)
        r = self.client.post(f"/api/v1/classes/schedules/{sched.id}/stop/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["cancelled_sessions"], 1)
        sched.refresh_from_db()
        past.refresh_from_db()
        future.refresh_from_db()
        b.refresh_from_db()
        self.assertFalse(sched.is_active)
        self.assertEqual(sched.recurrence_end_date, self.today)
        self.assertEqual(past.status, "scheduled")  # history kept
        self.assertEqual((future.status, b.status), ("cancelled", "cancelled"))

    def test_members_cannot_stop_or_cancel(self):
        s = self.session(self.today + timedelta(days=2))
        c = APIClient()
        c.force_authenticate(user=self.member)
        c.credentials(HTTP_HOST="ironclad.fitnexus.com")
        self.assertEqual(c.patch(f"/api/v1/classes/sessions/{s.id}/", {"status": "cancelled"}, format="json").status_code, 403)
