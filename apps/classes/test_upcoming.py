"""GET /api/v1/classes/upcoming/ — the member-safe timetable used for self-booking."""

from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.bookings.models import Booking
from apps.classes.models import ClassSession, ClassType
from apps.tenants.models import Gym

URL = "/api/v1/classes/upcoming/"


class UpcomingClassesTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")

        def user(name, gym, role, first=""):
            u = User.objects.create_user(username=name, email=f"{name}@example.com", password="x", first_name=first)
            GymMembership.objects.create(gym=gym, user=u, role=role)
            return u

        self.coach = user("coach", self.gym, "trainer", first="Hamza")
        self.member = user("member", self.gym, "member")
        self.other = user("other", self.gym, "member")
        self.outsider = user("outsider", self.rival, "member")
        rival_coach = user("rivalcoach", self.rival, "trainer")

        self.yoga = ClassType.objects.create(gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=2)
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)

        def session(day, start, status="scheduled", gym=None, coach=None, ctype=None, notes=""):
            return ClassSession.objects.create(
                gym=gym or self.gym, class_type=ctype or self.yoga, instructor=coach or self.coach, date=day,
                start_time=start, end_time=(datetime.combine(day, start) + timedelta(hours=1)).time(),
                capacity=2, status=status, notes=notes, location="Studio A",
            )

        self.open = session(tomorrow, time(7), notes="private staff note")
        self.full = session(tomorrow, time(9))
        self.cancelled = session(tomorrow, time(11), status="cancelled")
        self.far = session(today + timedelta(days=20), time(7))
        self.past = session(today - timedelta(days=1), time(7), status="completed")
        rival_type = ClassType.objects.create(gym=self.rival, name="Rival HIIT", default_duration_minutes=60, default_capacity=5)
        session(tomorrow, time(7), gym=self.rival, coach=rival_coach, ctype=rival_type)

        from apps.memberships.models import Membership, MembershipPlan

        plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="50.00", billing_interval="monthly", duration_days=30
        )
        for u in (self.member, self.other):
            Membership.objects.create(
                gym=self.gym, user=u, plan=plan, status="active", start_date=today, end_date=today + timedelta(days=30)
            )
        Booking.objects.create(gym=self.gym, user=self.other, session=self.full, status="confirmed")
        Booking.objects.create(gym=self.gym, user=self.member, session=self.full, status="confirmed")
        self.client = APIClient()

    def get(self, who, query=""):
        self.client.force_authenticate(user=who)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        return self.client.get(URL + query)

    def test_member_sees_only_open_upcoming_sessions_of_own_gym(self):
        response = self.get(self.member)
        self.assertEqual(response.status_code, 200)
        ids = [row["id"] for row in response.data]
        self.assertEqual(ids, [str(self.open.id), str(self.full.id)])  # not cancelled, past, far, or rival gym

    def test_shows_spots_left_and_only_my_own_booking(self):
        rows = {row["id"]: row for row in self.get(self.member).data}
        self.assertEqual(rows[str(self.open.id)]["spots_left"], 2)
        self.assertIsNone(rows[str(self.open.id)]["my_booking_id"])
        self.assertEqual(rows[str(self.full.id)]["spots_left"], 0)
        self.assertEqual(rows[str(self.full.id)]["my_booking_status"], "confirmed")
        # Another member does not see that booking as theirs.
        other_rows = {row["id"]: row for row in self.get(self.other).data}
        self.assertEqual(other_rows[str(self.full.id)]["my_booking_status"], "confirmed")
        self.assertIsNone(other_rows[str(self.open.id)]["my_booking_status"])

    def test_no_private_fields(self):
        row = self.get(self.member).data[0]
        self.assertEqual(row["instructor_name"], "Hamza")
        self.assertNotIn("notes", row)
        self.assertNotIn("instructor", row)
        self.assertNotIn("private staff note", str(self.get(self.member).content))
        self.assertNotIn("other@example.com", str(self.get(self.member).content))

    def test_days_window_and_validation(self):
        self.assertEqual(len(self.get(self.member, "?days=30").data), 3)
        for bad in ("0", "31", "abc"):
            self.assertEqual(self.get(self.member, f"?days={bad}").status_code, 400, bad)

    def test_user_of_another_gym_is_refused(self):
        self.assertEqual(self.get(self.outsider).status_code, 403)

    def test_anonymous_is_refused(self):
        response = APIClient().get(URL, HTTP_HOST="ironclad.fitnexus.com")
        self.assertEqual(response.status_code, 401)

    def test_member_can_then_book_and_cannot_book_a_full_class(self):
        self.client.force_authenticate(user=self.member)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        ok = self.client.post("/api/v1/bookings/", {"user": self.member.id, "session": str(self.open.id)}, format="json")
        self.assertEqual(ok.status_code, 201, ok.data)
        full = self.client.post("/api/v1/bookings/", {"user": self.other.id, "session": str(self.open.id)}, format="json")
        self.assertEqual(full.status_code, 403)  # members may only book for themselves
