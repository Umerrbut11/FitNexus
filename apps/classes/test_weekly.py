"""Weekly classes from the web page: schedule + generate-sessions with a location."""

from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.classes.models import ClassSession, ClassType
from apps.tenants.models import Gym


class WeeklyClassTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.zumba = ClassType.objects.create(gym=self.gym, name="Zumba", default_duration_minutes=45, default_capacity=20)
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        start = timezone.localdate() + timedelta(days=1)
        self.until = start + timedelta(days=27)
        r = self.client.post("/api/v1/classes/schedules/", {
            "class_type": str(self.zumba.id), "instructor": self.owner.id, "day_of_week": start.weekday(),
            "start_time": "17:00", "duration_minutes": 45, "capacity": 20,
            "recurrence_start_date": start.isoformat(), "recurrence_end_date": self.until.isoformat(),
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.schedule_id = r.data["id"]

    def generate(self, **body):
        return self.client.post(f"/api/v1/classes/schedules/{self.schedule_id}/generate-sessions/",
                                {"until_date": self.until.isoformat(), **body}, format="json")

    def test_location_is_applied_to_every_generated_session(self):
        r = self.generate(location="Studio C")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["created_count"], 4)
        self.assertTrue(all(s["location"] == "Studio C" for s in r.data["sessions"]))
        self.assertEqual(ClassSession.objects.filter(gym=self.gym, location="Studio C").count(), 4)

    def test_without_location_still_works(self):
        r = self.generate()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(ClassSession.objects.filter(gym=self.gym, location="").count(), 4)

    def test_overlong_location_refused(self):
        self.assertEqual(self.generate(location="x" * 101).status_code, 400)
        self.assertEqual(ClassSession.objects.filter(gym=self.gym).count(), 0)  # nothing half-created
