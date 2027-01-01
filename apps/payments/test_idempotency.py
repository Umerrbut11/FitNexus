"""Checklist 2027-01-02: money-moving POSTs with an Idempotency-Key are done once."""

import json
import threading
from datetime import date, timedelta

from django.core.cache import cache
from django.utils import timezone
from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.core.models import IdempotencyKey
from apps.memberships.models import Membership, MembershipPlan, Payment, Transaction
from apps.tenants.models import Gym

URL = "/api/v1/payments/record/"
KEY = "3f2b8c1e-2d4a-4b6c-9e8f-0a1b2c3d4e5f"


class RecordPaymentIdempotencyTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.desk = self._person("desk", "front_desk")
        self.other_desk = self._person("desk2", "front_desk")
        member = self._person("member", "member")
        plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="5000", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym, user=member, plan=plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self.client = APIClient()

    def _person(self, name, role):
        user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
        GymMembership.objects.create(gym=self.gym, user=user, role=role)
        return user

    def post(self, key=KEY, who=None, **data):
        self.client.force_authenticate(user=who or self.desk)
        headers = {"HTTP_HOST": "ironclad.fitnexus.com"}
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        body = {"membership": str(self.membership.id), "amount": "2000", "method_type": "cash", **data}
        return self.client.post(URL, body, format="json", **headers)

    def test_a_repeat_with_the_same_key_records_the_money_once(self):
        first, again = self.post(), self.post()
        self.assertEqual((first.status_code, again.status_code), (201, 201), first.data)
        self.assertEqual(json.loads(again.content), json.loads(first.content))
        self.assertEqual(again["Idempotent-Replayed"], "true")
        self.assertEqual(Transaction.objects.filter(payment__membership=self.membership).count(), 1)

    def test_without_a_key_each_post_counts_as_before(self):
        self.post(key=None)
        self.post(key=None)
        self.assertEqual(Transaction.objects.filter(payment__membership=self.membership).count(), 2)

    def test_the_same_key_with_another_amount_is_refused(self):
        self.post()
        other = self.post(amount="999")
        self.assertEqual(other.status_code, 422)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_a_refused_request_frees_its_key(self):
        refused = self.post(method_type="bitcoin")
        self.assertEqual(refused.status_code, 400)
        self.assertFalse(IdempotencyKey.objects.exists())
        self.assertEqual(self.post().status_code, 201)

    def test_keys_belong_to_one_user(self):
        self.post()
        theirs = self.post(who=self.other_desk)
        self.assertEqual(theirs.status_code, 201)
        self.assertNotIn("Idempotent-Replayed", theirs)
        self.assertEqual(Transaction.objects.count(), 2)

    def test_bad_keys_are_refused_before_anything_happens(self):
        for bad in ("short", "has space 123", "x" * 101, "semi;colon-123"):
            self.assertEqual(self.post(key=bad).status_code, 422, bad)
        self.assertFalse(Payment.objects.exists())

    def test_keys_older_than_a_day_are_removed(self):
        self.post()
        IdempotencyKey.objects.update(created_at=timezone.now() - timedelta(hours=25))
        self.post(key="another-key-1234", amount="1000")
        self.assertEqual(list(IdempotencyKey.objects.values_list("key", flat=True)), ["another-key-1234"])


class ParallelDoubleTapTests(TransactionTestCase):
    """Four copies of one request at the same moment (a shaky connection retrying): one payment."""

    def test_parallel_copies_record_the_money_once(self):
        cache.clear()
        gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        desk = User.objects.create_user(username="desk", email="desk@example.com", password="x")
        GymMembership.objects.create(gym=gym, user=desk, role="front_desk")
        member = User.objects.create_user(username="member", email="member@example.com", password="x")
        GymMembership.objects.create(gym=gym, user=member, role="member")
        plan = MembershipPlan.objects.create(
            gym=gym, name="Monthly", price="5000", billing_interval="monthly", duration_days=30
        )
        membership = Membership.objects.create(
            gym=gym, user=member, plan=plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        codes: list[int] = []

        def send():
            try:
                client = APIClient()
                client.force_authenticate(user=desk)
                r = client.post(
                    URL,
                    {"membership": str(membership.id), "amount": "2000", "method_type": "cash"},
                    format="json",
                    HTTP_HOST="ironclad.fitnexus.com",
                    HTTP_IDEMPOTENCY_KEY=KEY,
                )
                codes.append(r.status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=send) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(codes, [201] * 4)
        self.assertEqual(Transaction.objects.count(), 1)
