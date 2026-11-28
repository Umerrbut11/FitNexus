"""Analytics charts label people by their real name (or email), not their login username."""

from datetime import time, timedelta

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.attendance.models import CheckIn
from apps.classes.models import ClassSession, ClassType
from apps.tenants.models import Gym


class AnalyticsDisplayNameTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.coach = User.objects.create_user(
            username="coach_login", email="coach@ironclad.example", password="x", first_name="Hamza", last_name="Khan"
        )
        GymMembership.objects.create(gym=self.gym, user=self.coach, role="trainer")
        self.member = User.objects.create_user(
            username="member_login", email="ayesha@ironclad.example", password="x", first_name="Ayesha"
        )
        self.no_name = User.objects.create_user(username="anon_login", email="anon@ironclad.example", password="x")
        for u in (self.member, self.no_name):
            GymMembership.objects.create(gym=self.gym, user=u, role="member")
            CheckIn.objects.create(gym=self.gym, user=u, method="manual", checked_in_by=self.owner)
        yoga = ClassType.objects.create(gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=10)
        ClassSession.objects.create(
            gym=self.gym, class_type=yoga, instructor=self.coach, date=timezone.localdate() - timedelta(days=1),
            start_time=time(7), end_time=time(8), capacity=10, status="completed",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")

    def test_most_active_members_use_full_name_or_email(self):
        data = self.client.get("/api/v1/analytics/attendance/").data["data"]
        names = {row["user_name"] for row in data["most_active_members"]}
        self.assertEqual(names, {"Ayesha", "anon@ironclad.example"})
        self.assertNotIn("member_login", str(data))

    def test_trainers_use_full_name(self):
        data = self.client.get("/api/v1/analytics/trainers/").data["data"]
        self.assertEqual(data["trainers"][0]["trainer_name"], "Hamza Khan")
        self.assertNotIn("coach_login", str(data))
