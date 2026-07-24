"""
Tests for the Attendance API (CheckIn viewset).
"""

from datetime import date, time, timedelta

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.attendance.models import CheckIn
from apps.bookings.models import Booking
from apps.classes.models import ClassSession, ClassType
from apps.tenants.models import Gym


class AttendanceAPITestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")

        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")

        self.front_desk = User.objects.create_user(username="frontdesk", email="fd@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.front_desk, role="front_desk")

        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

        self.other_member = User.objects.create_user(
            username="othermember", email="othermember@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=self.other_member, role="member")

        self.other_gym_owner = User.objects.create_user(
            username="rivalowner", email="owner@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_owner, role="owner")

        self.class_type = ClassType.objects.create(
            gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=20
        )
        self.session = ClassSession.objects.create(
            gym=self.gym, class_type=self.class_type, instructor=self.owner,
            date=date.today() + timedelta(days=1), start_time=time(18, 0), end_time=time(19, 0), capacity=20,
        )
        self.booking = Booking.objects.create(gym=self.gym, user=self.member, session=self.session)

        self.other_ct = ClassType.objects.create(
            gym=self.other_gym, name="Boxing", default_duration_minutes=45, default_capacity=10
        )
        self.other_session = ClassSession.objects.create(
            gym=self.other_gym, class_type=self.other_ct, instructor=self.other_gym_owner,
            date=date.today() + timedelta(days=1), start_time=time(9, 0), end_time=time(10, 0), capacity=10,
        )
        self.other_booking = Booking.objects.create(
            gym=self.other_gym, user=self.other_gym_owner, session=self.other_session
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get("/api/v1/attendance/")
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get("/api/v1/attendance/")
        self.assertEqual(resp.status_code, 403)

    # --- staff vs member read scoping -----------------------------------------

    def test_owner_sees_all_checkins_at_gym(self):
        CheckIn.objects.create(gym=self.gym, user=self.member, method="self_service")
        CheckIn.objects.create(gym=self.gym, user=self.other_member, method="self_service")
        self._auth(self.owner)
        resp = self.client.get("/api/v1/attendance/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 2)

    def test_member_sees_only_own_checkins(self):
        own = CheckIn.objects.create(gym=self.gym, user=self.member, method="self_service")
        CheckIn.objects.create(gym=self.gym, user=self.other_member, method="self_service")
        self._auth(self.member)
        resp = self.client.get("/api/v1/attendance/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 1)
        self.assertEqual(resp.data["results"][0]["id"], str(own.id))

    def test_member_cannot_retrieve_another_members_checkin(self):
        other = CheckIn.objects.create(gym=self.gym, user=self.other_member, method="self_service")
        self._auth(self.member)
        resp = self.client.get(f"/api/v1/attendance/{other.id}/")
        self.assertEqual(resp.status_code, 404)

    # --- write access (staff only) ---------------------------------------------

    def test_front_desk_can_create_manual_checkin(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            "/api/v1/attendance/",
            {"user": str(self.member.id), "method": "manual", "checked_in_by": str(self.front_desk.id)},
        )
        self.assertEqual(resp.status_code, 201)
        created = CheckIn.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_member_cannot_create_own_checkin(self):
        self._auth(self.member)
        resp = self.client.post(
            "/api/v1/attendance/",
            {"user": str(self.member.id), "method": "self_service"},
        )
        self.assertEqual(resp.status_code, 403)

    # --- validation mirrors model clean() as clean 400s, not 500s ---------------

    def test_manual_checkin_without_staff_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/attendance/",
            {"user": str(self.member.id), "method": "manual"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("checked_in_by", resp.data)

    def test_self_service_checkin_with_staff_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/attendance/",
            {"user": str(self.member.id), "method": "self_service", "checked_in_by": str(self.owner.id)},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("checked_in_by", resp.data)

    def test_booking_user_mismatch_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/attendance/",
            {
                "user": str(self.other_member.id),  # not the booking's user
                "booking": str(self.booking.id),
                "method": "manual",
                "checked_in_by": str(self.owner.id),
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("booking", resp.data)

    def test_cross_tenant_booking_returns_400_not_500(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/attendance/",
            {
                "user": str(self.member.id),
                "booking": str(self.other_booking.id),  # different gym
                "method": "manual",
                "checked_in_by": str(self.owner.id),
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("booking", resp.data)

    # --- valid create + tenant isolation ---------------------------------------

    def test_valid_manual_checkin_with_booking_created(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            "/api/v1/attendance/",
            {
                "user": str(self.member.id),
                "booking": str(self.booking.id),
                "method": "manual",
                "checked_in_by": str(self.front_desk.id),
            },
        )
        self.assertEqual(resp.status_code, 201)

    def test_other_gym_owner_cannot_see_this_gyms_checkins(self):
        CheckIn.objects.create(gym=self.gym, user=self.member, method="self_service")
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get("/api/v1/attendance/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 0)

    # --- delete follows soft-delete convention ----------------------------------

    def test_delete_soft_deletes_not_hard_deletes(self):
        checkin = CheckIn.objects.create(gym=self.gym, user=self.member, method="self_service")
        self._auth(self.owner)
        resp = self.client.delete(f"/api/v1/attendance/{checkin.id}/")
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(CheckIn.objects.for_tenant(self.gym).filter(pk=checkin.id).count(), 0)
        self.assertEqual(CheckIn.objects.all_with_deleted().filter(pk=checkin.id).count(), 1)