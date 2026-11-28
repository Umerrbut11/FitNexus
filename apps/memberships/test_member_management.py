from datetime import date, timedelta

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, MembershipPlan
from apps.tenants.models import Gym


class MemberManagementAPITestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.gym = Gym.objects.create(name="Member Gym", slug="member-gym", email="member@gym.example")
        self.other_gym = Gym.objects.create(name="Other Gym", slug="other-gym", email="other@gym.example")
        self.owner = User.objects.create_user(username="owner", email="owner@member-gym.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.member = User.objects.create_user(username="member", email="member@member-gym.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.other_owner = User.objects.create_user(username="otherowner", email="owner@other-gym.example", password="x")
        GymMembership.objects.create(gym=self.other_gym, user=self.other_owner, role="owner")
        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="1000.00", billing_interval="monthly", duration_days=30
        )
        self.other_plan = MembershipPlan.objects.create(
            gym=self.other_gym, name="Other", price="500.00", billing_interval="monthly", duration_days=30
        )

    def _auth(self, user):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST="member-gym.fitnexus.com")

    def test_owner_can_list_members(self):
        self._auth(self.owner)
        Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        response = self.client.get("/api/v1/members/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["email"], self.member.email)
        self.assertEqual(response.data["results"][0]["plan_name"], "Monthly")

    def test_member_management_is_staff_only(self):
        self._auth(self.member)
        response = self.client.get("/api/v1/members/")
        self.assertEqual(response.status_code, 403)

    def test_owner_can_create_member_account_role_and_membership_atomically(self):
        self._auth(self.owner)
        response = self.client.post(
            "/api/v1/members/",
            {
                "email": "new.member@example.com",
                "first_name": "New",
                "last_name": "Member",
                "password": "Member123!",
                "plan_id": str(self.plan.id),
                "start_date": str(date.today()),
                "status": "active",
                "auto_renew": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email="new.member@example.com")
        self.assertTrue(GymMembership.objects.filter(gym=self.gym, user=user, role="member", is_active=True).exists())
        membership = Membership.objects.get(gym=self.gym, user=user)
        self.assertEqual(membership.plan_id, self.plan.id)
        self.assertEqual(membership.end_date, date.today() + timedelta(days=30))

    def test_cross_tenant_plan_cannot_be_used(self):
        self._auth(self.owner)
        response = self.client.post(
            "/api/v1/members/",
            {
                "email": "cross@example.com",
                "first_name": "Cross",
                "last_name": "Tenant",
                "password": "Member123!",
                "plan_id": str(self.other_plan.id),
                "start_date": str(date.today()),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_list_never_leaks_other_tenant_members(self):
        other_member = User.objects.create_user(username="othermember", email="member@other-gym.example", password="x")
        GymMembership.objects.create(gym=self.other_gym, user=other_member, role="member")
        self._auth(self.owner)
        response = self.client.get("/api/v1/members/")
        self.assertEqual(response.status_code, 200)
        emails = [row["email"] for row in response.data["results"]]
        self.assertNotIn(other_member.email, emails)

    def test_owner_can_update_member_and_membership(self):
        self._auth(self.owner)
        membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        gym_member = GymMembership.objects.get(gym=self.gym, user=self.member)
        response = self.client.patch(
            f"/api/v1/members/{gym_member.id}/",
            {"first_name": "Updated", "status": "frozen", "auto_renew": True, "is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["first_name"], "Updated")
        self.assertEqual(response.data["status"], "frozen")
        self.assertFalse(response.data["is_active"])
        self.assertFalse(GymMembership.objects.get(pk=gym_member.id).is_active)
        self.assertEqual(Membership.objects.get(pk=membership.id).status, "frozen")


class RemoveMemberTests(APITestCase):
    """DELETE /api/v1/members/<id>/ — soft remove (keeps history)."""

    def setUp(self):
        from datetime import date, time, timedelta

        from apps.bookings.models import Booking
        from apps.classes.models import ClassSession, ClassType
        from apps.memberships.models import Membership, MembershipPlan
        from apps.tenants.models import Gym

        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.desk = User.objects.create_user(username="desk", email="desk@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.desk, role="front_desk")
        self.member = User.objects.create_user(username="m", email="m@ironclad.example", password="x")
        self.role = GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        plan = MembershipPlan.objects.create(gym=self.gym, name="M", price="10", billing_interval="monthly", duration_days=30)
        self.membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        ct = ClassType.objects.create(gym=self.gym, name="Yoga", default_duration_minutes=60, default_capacity=5)

        def session(day):
            return ClassSession.objects.create(gym=self.gym, class_type=ct, instructor=self.owner, date=day,
                                               start_time=time(7), end_time=time(8), capacity=5)

        self.future = Booking.objects.create(gym=self.gym, user=self.member, session=session(date.today() + timedelta(days=2)))
        self.past = Booking.objects.create(gym=self.gym, user=self.member, session=session(date.today() - timedelta(days=2)),
                                           status="attended")
        self.url = f"/api/v1/members/{self.role.id}/"

    def delete(self, who):
        client = APIClient()
        client.force_authenticate(user=who)
        client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        return client.delete(self.url)

    def test_owner_removes_member_softly(self):
        self.assertEqual(self.delete(self.owner).status_code, 204)
        self.role.refresh_from_db()
        self.membership.refresh_from_db()
        self.future.refresh_from_db()
        self.past.refresh_from_db()
        self.assertFalse(self.role.is_active)
        self.assertEqual(self.membership.status, "cancelled")
        self.assertEqual(self.future.status, "cancelled")
        self.assertEqual(self.past.status, "attended")  # history kept
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())  # account kept

    def test_front_desk_cannot_remove(self):
        self.assertEqual(self.delete(self.desk).status_code, 403)
        self.role.refresh_from_db()
        self.assertTrue(self.role.is_active)

    def test_cannot_remove_staff_through_members_endpoint(self):
        staff_role = GymMembership.objects.get(user=self.desk)
        client = APIClient()
        client.force_authenticate(user=self.owner)
        client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        self.assertEqual(client.delete(f"/api/v1/members/{staff_role.id}/").status_code, 404)

    def test_removed_member_can_be_restored(self):
        self.delete(self.owner)
        client = APIClient()
        client.force_authenticate(user=self.owner)
        client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        r = client.patch(self.url, {"is_active": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.role.refresh_from_db()
        self.assertTrue(self.role.is_active)
