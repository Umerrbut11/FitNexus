"""
Tests for the Memberships API (MembershipPlan, Membership viewsets).
"""

from datetime import date, timedelta

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, MembershipPlan
from apps.tenants.models import Gym


class MembershipsAPITestCase(APITestCase):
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

        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="49.99", billing_interval="monthly", duration_days=30
        )
        self.other_gym_plan = MembershipPlan.objects.create(
            gym=self.other_gym, name="Monthly Rival", price="39.99", billing_interval="monthly", duration_days=30
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- MembershipPlan: read access -----------------------------------------

    def test_any_authenticated_tenant_user_can_list_plans(self):
        self._auth(self.member)
        resp = self.client.get("/api/v1/memberships/plans/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 1)
        self.assertEqual(resp.data["results"][0]["name"], "Monthly")

    def test_plan_list_does_not_leak_other_tenant_plans(self):
        self._auth(self.owner)
        resp = self.client.get("/api/v1/memberships/plans/")
        names = [p["name"] for p in resp.data["results"]]
        self.assertNotIn("Monthly Rival", names)

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get("/api/v1/memberships/plans/")
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        # No subdomain, no X-Tenant-ID header -> request.tenant is None
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get("/api/v1/memberships/plans/")
        self.assertEqual(resp.status_code, 403)

    # --- MembershipPlan: write access (owner/manager only) ---------------------

    def test_owner_can_create_plan(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/memberships/plans/",
            {"name": "Annual", "price": "499.99", "billing_interval": "annual", "duration_days": 365},
        )
        self.assertEqual(resp.status_code, 201)
        created = MembershipPlan.objects.get(name="Annual")
        self.assertEqual(created.gym_id, self.gym.id)

    def test_member_cannot_create_plan(self):
        self._auth(self.member)
        resp = self.client.post(
            "/api/v1/memberships/plans/",
            {"name": "Annual", "price": "499.99", "billing_interval": "annual", "duration_days": 365},
        )
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_cannot_create_plan(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            "/api/v1/memberships/plans/",
            {"name": "Annual", "price": "499.99", "billing_interval": "annual", "duration_days": 365},
        )
        self.assertEqual(resp.status_code, 403)

    def test_client_cannot_set_gym_field_directly(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/memberships/plans/",
            {
                "name": "Sneaky",
                "price": "1.00",
                "billing_interval": "monthly",
                "duration_days": 30,
                "gym": str(self.other_gym.id),
            },
        )
        self.assertEqual(resp.status_code, 201)
        created = MembershipPlan.objects.get(name="Sneaky")
        self.assertEqual(created.gym_id, self.gym.id)  # ignored client-supplied gym, used request.tenant

    # --- Membership: read access (staff sees all, member sees own only) --------

    def test_owner_sees_all_memberships_at_gym(self):
        Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        Membership.objects.create(
            gym=self.gym, user=self.other_member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self._auth(self.owner)
        resp = self.client.get("/api/v1/memberships/members/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 2)

    def test_member_sees_only_own_membership(self):
        own = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        Membership.objects.create(
            gym=self.gym, user=self.other_member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self._auth(self.member)
        resp = self.client.get("/api/v1/memberships/members/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 1)
        self.assertEqual(resp.data["results"][0]["id"], str(own.id))

    def test_member_cannot_retrieve_another_members_membership(self):
        other = Membership.objects.create(
            gym=self.gym, user=self.other_member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self._auth(self.member)
        resp = self.client.get(f"/api/v1/memberships/members/{other.id}/")
        self.assertEqual(resp.status_code, 404)  # queryset-scoped out, not merely permission-denied

    def test_member_can_retrieve_own_membership(self):
        own = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self._auth(self.member)
        resp = self.client.get(f"/api/v1/memberships/members/{own.id}/")
        self.assertEqual(resp.status_code, 200)

    # --- Membership: write access (staff only, not self-service) --------------

    def test_front_desk_can_create_membership(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            "/api/v1/memberships/members/",
            {
                "user": str(self.member.id),
                "plan": str(self.plan.id),
                "status": "active",
                "start_date": str(date.today()),
                "end_date": str(date.today() + timedelta(days=30)),
            },
        )
        self.assertEqual(resp.status_code, 201)
        created = Membership.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_member_cannot_create_own_membership(self):
        self._auth(self.member)
        resp = self.client.post(
            "/api/v1/memberships/members/",
            {
                "user": str(self.member.id),
                "plan": str(self.plan.id),
                "status": "active",
                "start_date": str(date.today()),
                "end_date": str(date.today() + timedelta(days=30)),
            },
        )
        self.assertEqual(resp.status_code, 403)

    # --- cross-tenant plan assignment: must be a clean 400, not a 500 ------------

    def test_cross_tenant_plan_assignment_returns_400_not_500(self):
        self._auth(self.owner)
        resp = self.client.post(
            "/api/v1/memberships/members/",
            {
                "user": str(self.member.id),
                "plan": str(self.other_gym_plan.id),  # belongs to a DIFFERENT gym
                "status": "active",
                "start_date": str(date.today()),
                "end_date": str(date.today() + timedelta(days=30)),
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("plan", resp.data)

    # --- tenant isolation across gyms -----------------------------------------

    def test_owner_of_other_gym_cannot_see_this_gyms_memberships(self):
        Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get("/api/v1/memberships/members/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["results"]), 0)

    def test_owner_cannot_retrieve_membership_via_id_across_tenant_by_switching_host(self):
        membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=self.plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        # other_gym_owner authenticated, but requesting via THIS gym's subdomain --
        # they have no GymMembership at self.gym, so HasGymRole denies, and
        # IsResourceOwner denies too (they're not membership.user) -> 404 (queryset-scoped).
        # Since the 2026-11-28 security review IsTenantScoped already refuses
        # non-members of the gym, so 403 is the expected answer now.
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(f"/api/v1/memberships/members/{membership.id}/")
        self.assertIn(resp.status_code, (403, 404))
