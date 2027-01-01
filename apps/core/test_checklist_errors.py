"""Checklist 2027-01-02: built-in error tracking (counted per gym, no message, nothing sent out)."""

from unittest import mock

from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.core.error_log import on_task_failure, record_error, where
from apps.core.models import ErrorEvent
from apps.payments.views import PaymentMethodViewSet
from apps.tenants.models import Gym

SECRET = "member Ali 0300-1234567 password=hunter2"


def _boom(*_args, **_kwargs):
    raise RuntimeError(SECRET)


class ErrorTrackingTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")
        self.owner = self._person("owner", self.gym, "owner")
        self.rival_owner = self._person("rowner", self.rival, "owner")
        self.manager = self._person("manager", self.gym, "manager")

    def _person(self, name, gym, role):
        user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
        GymMembership.objects.create(gym=gym, user=user, role=role)
        return user

    def _client(self, who, host="ironclad.fitnexus.com"):
        client = APIClient(raise_request_exception=False)
        client.force_authenticate(user=who)
        client.credentials(HTTP_HOST=host)
        return client

    def test_a_crash_is_counted_for_its_gym_without_the_message(self):
        crashing = self._client(self.owner)
        with mock.patch.object(PaymentMethodViewSet, "get_queryset", _boom):
            for _ in range(3):
                self.assertEqual(crashing.get("/api/v1/payment-methods/").status_code, 500)
        rows = self._client(self.owner).get("/api/v1/errors/").json()["results"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["source"], row["error_type"], row["count"]), ("web", "RuntimeError", 3))
        self.assertTrue(row["route"].startswith("GET /api/v1/payment-methods"))
        self.assertTrue(row["location"].startswith("core/test_checklist_errors.py:_boom:"))  # innermost
        self.assertEqual(len(row["last_request_id"]), 32)
        stored = ErrorEvent.objects.get()
        self.assertEqual(stored.gym, self.gym)
        for value in vars(stored).values():
            self.assertNotIn("hunter2", str(value))
            self.assertNotIn("0300-1234567", str(value))

    def test_only_the_owner_sees_it_and_only_for_their_gym(self):
        record_error(RuntimeError("x"), source="web", route="GET /x/", gym=self.rival)
        self.assertEqual(self._client(self.owner).get("/api/v1/errors/").json()["results"], [])
        self.assertEqual(self._client(self.manager).get("/api/v1/errors/").status_code, 403)
        rival = self._client(self.rival_owner, host="rival.fitnexus.com").get("/api/v1/errors/").json()
        self.assertEqual(len(rival["results"]), 1)

    def test_a_failed_task_is_counted_without_a_gym(self):
        class Task:
            name = "apps.notifications.tasks.send_pending_emails"

        on_task_failure(sender=Task(), exception=ValueError("x"))
        row = ErrorEvent.objects.get()
        self.assertEqual((row.gym, row.source, row.route), (None, "task", f"task {Task.name}"))

    def test_tracking_never_raises(self):
        with mock.patch("apps.core.models.ErrorEvent.objects.filter", side_effect=RuntimeError("db down")):
            with self.assertLogs("apps.core.error_log", level="WARNING"):
                record_error(RuntimeError("x"), source="web", route="GET /x/")

    def test_where_skips_frames_outside_our_apps(self):
        try:
            int("nope")
        except ValueError as exc:
            location, place = where(exc)
        self.assertTrue(location.startswith("core/test_checklist_errors.py:test_where_skips"))
        self.assertTrue(place.endswith("test_where_skips_frames_outside_our_apps"))
