"""
Tests for the Analytics API.
"""

from datetime import date, time, timedelta

from django.utils import timezone
from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.attendance.models import CheckIn
from apps.bookings.models import Booking
from apps.classes.models import ClassSession, ClassType
from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod, Transaction
from apps.tenants.models import Gym
from apps.trainers.models import Trainer
from apps.workouts.models import Exercise, WorkoutPlan, WorkoutPlanExercise


class AnalyticsAPITestCase(APITestCase):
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

        self.member2 = User.objects.create_user(username="member2", email="member2@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member2, role="member")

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

        # Memberships + revenue
        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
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
            gym=self.gym, membership=self.membership, amount_due="100.00", due_date=date.today()
        )
        self.transaction = Transaction.objects.create(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            status="completed",
            amount="100.00",
            processed_at=timezone.now(),
        )

        # Classes + bookings (session with TWO bookings — the exact
        # shape that exposed the fan-out bug during implementation)
        self.class_type = ClassType.objects.create(
            gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=10
        )
        self.other_class_type = ClassType.objects.create(
            gym=self.gym, name="Boxing", default_duration_minutes=45, default_capacity=5
        )
        self.session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.trainer_user,
            date=date.today(),
            start_time=time(9, 0),
            end_time=time(10, 0),
            capacity=10,
            status="completed",
        )
        self.booking1 = Booking.objects.create(gym=self.gym, user=self.member, session=self.session, status="attended")
        self.booking2 = Booking.objects.create(gym=self.gym, user=self.member2, session=self.session, status="confirmed")
        self.cancelled_booking_session = ClassSession.objects.create(
            gym=self.gym,
            class_type=self.other_class_type,
            instructor=self.other_trainer_user,
            date=date.today(),
            start_time=time(14, 0),
            end_time=time(15, 0),
            capacity=5,
            status="scheduled",
        )

        # Attendance
        CheckIn.objects.create(gym=self.gym, user=self.member, booking=self.booking1, method="self_service")
        CheckIn.objects.create(gym=self.gym, user=self.member2, booking=self.booking2, method="self_service")

        # Workouts — trainer and other_trainer each have their own plan
        self.exercise = Exercise.objects.create(gym=self.gym, name="Squat", muscle_group="legs")
        self.plan_own = WorkoutPlan.objects.create(
            gym=self.gym, name="Own Plan", created_by=self.trainer, difficulty_level="beginner"
        )
        WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.plan_own, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self.plan_other = WorkoutPlan.objects.create(
            gym=self.gym, name="Other Plan", created_by=self.other_trainer, difficulty_level="advanced"
        )
        WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.plan_other, exercise=self.exercise, order=1, sets=5, reps="5"
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 403)

    # --- permission matrix: memberships & revenue (Owner/Manager only) ----------

    def test_owner_can_access_memberships_analytics(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 200)

    def test_manager_can_access_revenue_analytics(self):
        self._auth(self.manager)
        resp = self.client.get(reverse("v1:analytics-revenue"))
        self.assertEqual(resp.status_code, 200)

    def test_front_desk_cannot_access_memberships_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_cannot_access_revenue_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-revenue"))
        self.assertEqual(resp.status_code, 403)

    def test_trainer_cannot_access_revenue_analytics(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-revenue"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_memberships_analytics(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 403)

    # --- permission matrix: attendance/classes/bookings (+ Front Desk) ----------

    def test_front_desk_can_access_attendance_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-attendance"))
        self.assertEqual(resp.status_code, 200)

    def test_peak_hours_use_the_gyms_time_zone(self):
        # A check-in at 02:30 UTC is 07:30 in Karachi (UTC+5): it must count as hour 7, not 2.
        self.gym.timezone = "Asia/Karachi"
        self.gym.save(update_fields=["timezone"])
        CheckIn.objects.filter(gym=self.gym).delete()
        stamp = timezone.now().replace(hour=2, minute=30, second=0, microsecond=0)
        if stamp > timezone.now():
            stamp -= timedelta(days=1)
        check_in = CheckIn.objects.create(gym=self.gym, user=self.member, method="self_service")
        CheckIn.objects.filter(pk=check_in.pk).update(checked_in_at=stamp)
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-attendance"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["peak_attendance_hours"], [{"hour": 7, "count": 1}])

    def test_front_desk_can_access_classes_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-classes"))
        self.assertEqual(resp.status_code, 200)

    def test_front_desk_can_access_bookings_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-bookings"))
        self.assertEqual(resp.status_code, 200)

    def test_trainer_cannot_access_attendance_analytics(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-attendance"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_attendance_analytics(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:analytics-attendance"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_bookings_analytics(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:analytics-bookings"))
        self.assertEqual(resp.status_code, 403)

    # --- permission matrix: trainers/workouts (Owner/Manager full, Trainer self) -

    def test_owner_can_access_trainers_analytics(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 200)

    def test_trainer_can_access_own_trainers_analytics(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 200)

    def test_trainer_can_access_own_workouts_analytics(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 200)

    def test_front_desk_cannot_access_trainers_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_cannot_access_workouts_analytics(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_trainers_analytics(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_access_workouts_analytics(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 403)

    # --- tenant isolation: crafted cross-tenant requests -------------------------

    def test_other_gym_owner_sees_zero_membership_data(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["active_members"], 0)

    def test_other_gym_owner_sees_zero_revenue(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:analytics-revenue"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 0.0)

    def test_other_gym_owner_sees_zero_attendance(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:analytics-attendance"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["total_check_ins"], 0)

    def test_other_gym_owner_sees_zero_bookings(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:analytics-bookings"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["total_bookings"], 0)

    # --- trainer self-scoping (object-level enforcement) --------------------------

    def test_trainer_sees_only_own_sessions_in_trainer_analytics(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 200)
        rows = resp.data["data"]["trainers"]
        trainer_ids = {row["trainer_user_id"] for row in rows}
        self.assertIn(self.trainer_user.id, trainer_ids)
        self.assertNotIn(self.other_trainer_user.id, trainer_ids)

    def test_staff_sees_all_trainers_in_trainer_analytics(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 200)
        # Only trainer1 conducted a session in the fixture, but the
        # query must not be scoped away for staff.
        trainer_ids = {row["trainer_user_id"] for row in resp.data["data"]["trainers"]}
        self.assertIn(self.trainer_user.id, trainer_ids)

    def test_trainer_sees_only_own_workout_plans(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["workout_plans_created"], 1)

    def test_other_trainer_sees_only_their_own_workout_plan(self):
        self._auth(self.other_trainer_user)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["workout_plans_created"], 1)

    def test_staff_sees_all_workout_plans(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["workout_plans_created"], 2)
        self.assertIn("plans_by_trainer", resp.data["data"])

    def test_trainer_response_omits_plans_by_trainer_breakdown(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:analytics-workouts"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("plans_by_trainer", resp.data["data"])

    # --- metric correctness, including the fan-out regression guard --------------

    def test_membership_active_count_correct(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["active_members"], 1)
        self.assertEqual(resp.data["data"]["plan_distribution"], [{"plan_name": "Monthly", "count": 1}])

    def test_revenue_total_correct(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-revenue"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 100.0)
        self.assertEqual(float(resp.data["data"]["estimated_mrr"]), 100.0)

    def test_attendance_total_check_ins_correct(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-attendance"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["total_check_ins"], 2)
        self.assertEqual(resp.data["data"]["distinct_attendees"], 2)

    def test_class_utilization_not_inflated_by_multiple_bookings(self):
        """
        Regression guard for a real bug caught during implementation:
        a session with capacity=10 and TWO bookings must report
        total_capacity=10 (not 20). A naive join-based Count/Sum
        combination silently doubles capacity per extra booking — this
        test fails loudly if that regresses.
        """
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-classes"))
        self.assertEqual(resp.status_code, 200)
        row = resp.data["data"]["most_popular_classes"][0]
        self.assertEqual(row["total_capacity"], 10)
        self.assertEqual(row["total_bookings"], 2)
        self.assertEqual(float(row["utilization_percent"]), 20.0)

    def test_trainer_analytics_sessions_conducted_not_inflated(self):
        """Same fan-out hazard, same guard, for the trainers domain."""
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-trainers"))
        self.assertEqual(resp.status_code, 200)
        row = next(r for r in resp.data["data"]["trainers"] if r["trainer_user_id"] == self.trainer_user.id)
        self.assertEqual(row["sessions_conducted"], 1)
        self.assertEqual(row["total_capacity"], 10)

    def test_booking_cancellation_rate_correct(self):
        Booking.objects.create(
            gym=self.gym,
            user=self.member,
            session=self.cancelled_booking_session,
            status="cancelled",
            cancelled_at=timezone.now(),
        )
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-bookings"))
        self.assertEqual(resp.status_code, 200)
        # 3 total bookings created today: 2 confirmed/attended + 1 cancelled
        self.assertEqual(resp.data["data"]["total_bookings"], 3)
        self.assertAlmostEqual(float(resp.data["data"]["cancellation_rate_percent"]), 33.33, delta=0.1)

    # --- period filtering -------------------------------------------------------

    def test_default_period_is_last_30_days(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-memberships"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["period"]["label"], "last_30_days")

    def test_invalid_period_returns_400(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-memberships"), {"period": "not_a_real_period"})
        self.assertEqual(resp.status_code, 400)

    def test_custom_start_date_without_end_date_returns_400(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-memberships"), {"start_date": "2026-01-01"})
        self.assertEqual(resp.status_code, 400)

    def test_custom_end_date_before_start_date_returns_400(self):
        self._auth(self.owner)
        resp = self.client.get(
            reverse("v1:analytics-memberships"), {"start_date": "2026-06-01", "end_date": "2026-01-01"}
        )
        self.assertEqual(resp.status_code, 400)

    def test_custom_date_range_excludes_out_of_range_data(self):
        self._auth(self.owner)
        resp = self.client.get(
            reverse("v1:analytics-revenue"),
            {"start_date": "2020-01-01", "end_date": "2020-01-31"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(float(resp.data["data"]["total_revenue"]), 0.0)
        self.assertEqual(resp.data["period"]["label"], "custom")

    def test_today_period_works(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:analytics-attendance"), {"period": "today"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["total_check_ins"], 2)
