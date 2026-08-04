"""
Tests for the Dashboard API (Business, Trainer, Member dashboards) and
the two new Analytics helper functions this milestone added.
"""

from datetime import time, timedelta

from django.utils import timezone
from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.analytics.services import get_expiring_memberships, get_pending_payments
from apps.bookings.models import Booking
from apps.classes.models import ClassType, ClassSession
from apps.memberships.models import Membership, MembershipPlan, Payment
from apps.notifications.services import create_notification
from apps.notifications.models import Notification
from apps.tenants.models import Gym
from apps.trainers.models import Trainer


class DashboardAPITestCase(APITestCase):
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

        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

        self.other_gym_owner = User.objects.create_user(
            username="rivalowner", email="owner@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_owner, role="owner")

        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym,
            user=self.member,
            plan=self.plan,
            status="active",
            start_date=timezone.localdate(),
            end_date=timezone.localdate() + timedelta(days=30),
        )

        self.class_type = ClassType.objects.create(
            gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=10
        )
        self.todays_session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.trainer_user,
            date=timezone.localdate(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            capacity=10,
        )
        self.other_trainer_session_today = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.other_trainer_user,
            date=timezone.localdate(),
            start_time=time(14, 0),
            end_time=time(15, 0),
            capacity=10,
        )

        self.booking = Booking.objects.create(
            gym=self.gym, user=self.member, session=self.todays_session, status="confirmed"
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied_on_all_three_dashboards(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        for name in ["v1:dashboard-business", "v1:dashboard-trainer", "v1:dashboard-member"]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 403)

    # --- Business Dashboard: Owner + Manager identical access -------------------

    def test_owner_can_access_business_dashboard(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 200)

    def test_manager_can_access_business_dashboard(self):
        self._auth(self.manager)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 200)

    def test_front_desk_cannot_access_business_dashboard(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 403)

    def test_trainer_cannot_access_business_dashboard(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_business_dashboard(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 403)

    def test_business_dashboard_contains_every_expected_section(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 200)
        expected_keys = {
            "period", "membership", "revenue", "attendance", "classes",
            "bookings", "trainers", "workouts", "expiring_memberships",
            "pending_payments", "todays_sessions",
        }
        self.assertEqual(set(resp.data.keys()), expected_keys)

    def test_business_dashboard_todays_sessions_includes_all_gym_sessions(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(len(resp.data["todays_sessions"]), 2)

    def test_business_dashboard_reflects_real_membership_count(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.data["membership"]["active_members"], 1)

    # --- Trainer Dashboard -------------------------------------------------------

    def test_trainer_can_access_own_dashboard(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:dashboard-trainer"))
        self.assertEqual(resp.status_code, 200)

    def test_trainer_dashboard_sessions_scoped_to_self_only(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:dashboard-trainer"))
        self.assertEqual(len(resp.data["todays_sessions"]), 1)
        self.assertEqual(resp.data["todays_sessions"][0]["id"], str(self.todays_session.id))

    def test_other_trainer_dashboard_shows_only_their_own_session(self):
        self._auth(self.other_trainer_user)
        resp = self.client.get(reverse("v1:dashboard-trainer"))
        self.assertEqual(len(resp.data["todays_sessions"]), 1)
        self.assertEqual(resp.data["todays_sessions"][0]["id"], str(self.other_trainer_session_today.id))

    def test_owner_without_trainer_profile_cannot_access_trainer_dashboard(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:dashboard-trainer"))
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_cannot_access_trainer_dashboard(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:dashboard-trainer"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_trainer_dashboard(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:dashboard-trainer"))
        self.assertEqual(resp.status_code, 403)

    # --- Member Dashboard (any role, self-scoped) --------------------------------

    def test_member_can_access_own_dashboard(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:dashboard-member"))
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(resp.data["membership"])
        self.assertEqual(resp.data["membership"]["id"], str(self.membership.id))

    def test_member_dashboard_shows_own_upcoming_booking(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:dashboard-member"))
        self.assertEqual(len(resp.data["upcoming_bookings"]), 1)
        self.assertEqual(resp.data["upcoming_bookings"][0]["id"], str(self.booking.id))

    def test_member_dashboard_unread_notification_count(self):
        create_notification(self.gym, self.member, Notification.EventType.GENERAL_ANNOUNCEMENT, "Test")
        self._auth(self.member)
        resp = self.client.get(reverse("v1:dashboard-member"))
        self.assertEqual(resp.data["unread_notification_count"], 1)

    def test_member_dashboard_does_not_show_other_members_booking(self):
        other_member = User.objects.create_user(
            username="othermember", email="othermember@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=other_member, role="member")
        self._auth(other_member)
        resp = self.client.get(reverse("v1:dashboard-member"))
        self.assertEqual(len(resp.data["upcoming_bookings"]), 0)
        self.assertIsNone(resp.data["membership"])

    def test_owner_can_also_access_member_dashboard(self):
        # Any role can view their own member-style dashboard (matches
        # the Notifications ANY_ROLE precedent) -- an Owner simply has
        # no membership/bookings of their own here, so it's empty, not
        # forbidden.
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:dashboard-member"))
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data["membership"])

    # --- tenant isolation ----------------------------------------------------

    def test_other_gym_owner_sees_zero_data_on_business_dashboard(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:dashboard-business"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["membership"]["active_members"], 0)
        self.assertEqual(len(resp.data["todays_sessions"]), 0)

    def test_member_dashboard_tenant_isolated(self):
        other_member = User.objects.create_user(username="othergymmember", email="ogm@rival.example", password="x")
        GymMembership.objects.create(gym=self.other_gym, user=other_member, role="member")
        self.client.force_authenticate(user=other_member)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:dashboard-member"))
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data["membership"])


class DashboardAnalyticsHelperTestCase(APITestCase):
    """Direct tests for the two new Analytics functions this milestone added."""

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad2", email="hello2@ironclad.example")
        self.member = User.objects.create_user(username="member", email="member@ironclad2.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )

    def test_get_expiring_memberships_includes_within_window(self):
        membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=timezone.localdate() - timedelta(days=27), end_date=timezone.localdate() + timedelta(days=3),
        )
        result = get_expiring_memberships(self.gym)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["membership_id"], str(membership.id))
        self.assertEqual(result[0]["days_remaining"], 3)

    def test_get_expiring_memberships_excludes_outside_window(self):
        Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=timezone.localdate(), end_date=timezone.localdate() + timedelta(days=30),
        )
        result = get_expiring_memberships(self.gym, days_ahead=7)
        self.assertEqual(len(result), 0)

    def test_get_expiring_memberships_excludes_already_expired(self):
        Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="expired",
            start_date=timezone.localdate() - timedelta(days=40), end_date=timezone.localdate() - timedelta(days=5),
        )
        result = get_expiring_memberships(self.gym)
        self.assertEqual(len(result), 0)

    def test_get_pending_payments_includes_pending_and_partial(self):
        membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=timezone.localdate(), end_date=timezone.localdate() + timedelta(days=30),
        )
        Payment.objects.create(gym=self.gym, membership=membership, amount_due="100.00", due_date=timezone.localdate())
        result = get_pending_payments(self.gym)
        self.assertEqual(len(result), 1)

    def test_get_pending_payments_excludes_paid(self):
        membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=timezone.localdate(), end_date=timezone.localdate() + timedelta(days=30),
        )
        Payment.objects.create(
            gym=self.gym, membership=membership, amount_due="100.00", due_date=timezone.localdate(), status="paid"
        )
        result = get_pending_payments(self.gym)
        self.assertEqual(len(result), 0)

    def test_get_pending_payments_marks_overdue_correctly(self):
        membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=timezone.localdate(), end_date=timezone.localdate() + timedelta(days=30),
        )
        Payment.objects.create(
            gym=self.gym, membership=membership, amount_due="50.00", due_date=timezone.localdate() - timedelta(days=1)
        )
        result = get_pending_payments(self.gym)
        self.assertTrue(result[0]["is_overdue"])
