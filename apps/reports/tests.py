"""
Tests for the Reports API.
"""

from datetime import date, time, timedelta

from django.utils import timezone
from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.classes.models import ClassSession, ClassType
from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod, Transaction
from apps.reports.models import GeneratedReport
from apps.tenants.models import Gym
from apps.trainers.models import Trainer


class ReportsAPITestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")

        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")

        self.manager = User.objects.create_user(username="manager", email="manager@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.manager, role="manager")

        self.front_desk = User.objects.create_user(username="frontdesk", email="fd@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.front_desk, role="front_desk")

        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

        self.trainer_user = User.objects.create_user(
            username="trainer1", email="trainer1@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=self.trainer_user, role="trainer")
        self.trainer = Trainer.objects.create(gym=self.gym, user=self.trainer_user, bio="")

        self.other_trainer_user = User.objects.create_user(
            username="trainer2", email="trainer2@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=self.other_trainer_user, role="trainer")
        self.other_trainer = Trainer.objects.create(gym=self.gym, user=self.other_trainer_user, bio="")

        self.other_gym_owner = User.objects.create_user(
            username="rivalowner", email="owner@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_owner, role="owner")

        # Revenue data
        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="80.00", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym,
            user=self.member,
            plan=self.plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )
        self.payment_method = PaymentMethod.objects.create(gym=self.gym, method_type="cash", display_name="Cash")
        self.payment = Payment.objects.create(
            gym=self.gym, membership=self.membership, amount_due="80.00", due_date=date.today()
        )
        Transaction.objects.create(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            status="completed",
            amount="80.00",
            processed_at=timezone.now(),
        )

        # Classes/sessions for trainer-domain reports
        self.class_type = ClassType.objects.create(
            gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=10
        )
        ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.trainer_user,
            date=date.today(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            capacity=10,
            status="completed",
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_reports_at_all(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "attendance"})
        self.assertEqual(resp.status_code, 403)

    # --- create + full lifecycle, per report type ---------------------------

    def test_owner_can_create_revenue_report_and_it_completes(self):
        self._auth(self.owner)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "completed")
        self.assertIsNotNone(resp.data["data"])
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 80.0)

    def test_owner_can_create_membership_summary_report(self):
        self._auth(self.owner)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "membership_summary"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["data"]["active_members"], 1)

    def test_front_desk_can_create_attendance_report(self):
        self._auth(self.front_desk)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "attendance"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "completed")

    def test_front_desk_cannot_create_revenue_report(self):
        self._auth(self.front_desk)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_cannot_create_trainers_report(self):
        self._auth(self.front_desk)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "trainers"})
        self.assertEqual(resp.status_code, 403)

    def test_trainer_can_create_own_trainers_report(self):
        self._auth(self.trainer_user)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "trainers"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "completed")
        rows = resp.data["data"]["trainers"]
        trainer_ids = {row["trainer_user_id"] for row in rows}
        self.assertIn(self.trainer_user.id, trainer_ids)
        self.assertNotIn(self.other_trainer_user.id, trainer_ids)

    def test_trainer_cannot_create_revenue_report(self):
        self._auth(self.trainer_user)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.assertEqual(resp.status_code, 403)

    def test_owner_creating_trainers_report_sees_all_trainers(self):
        self._auth(self.owner)
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "trainers"})
        self.assertEqual(resp.status_code, 201)
        trainer_ids = {row["trainer_user_id"] for row in resp.data["data"]["trainers"]}
        self.assertIn(self.trainer_user.id, trainer_ids)

    # --- list/retrieve scoping by report type + trainer self-scoping --------

    def test_front_desk_list_never_shows_revenue_rows(self):
        self._auth(self.owner)
        self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        report_types = {row["report_type"] for row in results}
        self.assertNotIn("revenue", report_types)

    def test_trainer_list_excludes_other_trainers_reports(self):
        self._auth(self.trainer_user)
        own_resp = self.client.post(reverse("v1:report-list"), {"report_type": "trainers"})
        self.assertEqual(own_resp.status_code, 201)

        self._auth(self.other_trainer_user)
        other_resp = self.client.post(reverse("v1:report-list"), {"report_type": "trainers"})
        self.assertEqual(other_resp.status_code, 201)

        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        ids = {row["id"] for row in results}
        self.assertIn(own_resp.data["id"], ids)
        self.assertNotIn(other_resp.data["id"], ids)

    def test_owner_list_shows_all_report_types(self):
        self._auth(self.owner)
        self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.client.post(reverse("v1:report-list"), {"report_type": "attendance"})
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 2)

    def test_list_response_omits_data_field(self):
        self._auth(self.owner)
        self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertNotIn("data", results[0])

    def test_retrieve_includes_data_field(self):
        self._auth(self.owner)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        resp = self.client.get(reverse("v1:report-detail", args=[create_resp.data["id"]]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("data", resp.data)
        self.assertIsNotNone(resp.data["data"])

    # --- tenant isolation ----------------------------------------------------

    def test_other_gym_owner_sees_no_reports_from_this_gym(self):
        self._auth(self.owner)
        self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:report-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 0)

    def test_other_gym_owner_revenue_report_has_zero_data(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 0.0)

    # --- immutability ----------------------------------------------------------

    def test_put_not_allowed(self):
        self._auth(self.owner)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        resp = self.client.put(reverse("v1:report-detail", args=[create_resp.data["id"]]), {"report_type": "attendance"})
        self.assertEqual(resp.status_code, 405)

    def test_patch_not_allowed(self):
        self._auth(self.owner)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        resp = self.client.patch(reverse("v1:report-detail", args=[create_resp.data["id"]]), {"status": "failed"})
        self.assertEqual(resp.status_code, 405)

    def test_historical_snapshot_unaffected_by_later_data_changes(self):
        """
        The core requirement of this milestone: a completed report's
        data must remain exactly what it was at generation time, even
        after the underlying data changes.
        """
        self._auth(self.owner)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        self.assertEqual(float(create_resp.data["data"]["total_revenue"]), 80.0)

        # Underlying data changes after the report was generated.
        Transaction.objects.create(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            status="completed",
            amount="500.00",
            processed_at=timezone.now(),
        )

        resp = self.client.get(reverse("v1:report-detail", args=[create_resp.data["id"]]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 80.0)

    # --- deletion (staff only) --------------------------------------------------

    def test_owner_can_delete_report(self):
        self._auth(self.owner)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "revenue"})
        resp = self.client.delete(reverse("v1:report-detail", args=[create_resp.data["id"]]))
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(GeneratedReport.objects.for_tenant(self.gym).filter(pk=create_resp.data["id"]).count(), 0)

    def test_front_desk_cannot_delete_report(self):
        self._auth(self.owner)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "attendance"})
        self._auth(self.front_desk)
        resp = self.client.delete(reverse("v1:report-detail", args=[create_resp.data["id"]]))
        self.assertEqual(resp.status_code, 403)

    def test_trainer_cannot_delete_own_report(self):
        self._auth(self.trainer_user)
        create_resp = self.client.post(reverse("v1:report-list"), {"report_type": "trainers"})
        resp = self.client.delete(reverse("v1:report-detail", args=[create_resp.data["id"]]))
        self.assertEqual(resp.status_code, 403)

    # --- validation --------------------------------------------------------------

    def test_period_start_without_period_end_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:report-list"), {"report_type": "revenue", "period_start": "2026-01-01"}
        )
        self.assertEqual(resp.status_code, 400)

    def test_period_end_before_period_start_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:report-list"),
            {"report_type": "revenue", "period_start": "2026-06-01", "period_end": "2026-01-01"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_custom_period_respected_in_generated_report(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:report-list"),
            {"report_type": "revenue", "period_start": "2020-01-01", "period_end": "2020-01-31"},
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 0.0)
        self.assertEqual(resp.data["period_start"], "2020-01-01")
