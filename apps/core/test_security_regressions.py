"""
Security regression tests from the 2026-11-28 review.

Each test is an attack that worked before the fix.
"""

from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import MembershipPlan, PaymentMethod
from apps.tenants.models import Gym


class CrossTenantTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")
        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.outsider = User.objects.create_user(username="rivalowner", email="o@rival.example", password="x")
        GymMembership.objects.create(gym=self.rival, user=self.outsider, role="owner")
        self.suspended = User.objects.create_user(username="old", email="old@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.suspended, role="manager", is_active=False)
        MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )
        PaymentMethod.objects.create(gym=self.gym, method_type="cash", display_name="Cash")

    def _as(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    def test_user_of_another_gym_cannot_read_this_gyms_data(self):
        """Before: IsTenantScoped only checked that a gym was resolved, not that you belong to it."""
        self._as(self.outsider)
        for name in ("v1:paymentmethod-list",):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.get("/api/v1/memberships/plans/").status_code, 403)

    def test_x_tenant_id_header_of_another_gym_is_refused(self):
        self.client.force_authenticate(user=self.outsider)
        self.client.credentials(HTTP_HOST="localhost", HTTP_X_TENANT_ID=str(self.gym.id))
        self.assertEqual(self.client.get(reverse("v1:paymentmethod-list")).status_code, 403)

    def test_suspended_staff_lose_access(self):
        self._as(self.suspended)
        self.assertEqual(self.client.get(reverse("v1:paymentmethod-list")).status_code, 403)

    def test_member_of_the_gym_still_has_access(self):
        self._as(self.owner)
        self.assertEqual(self.client.get(reverse("v1:paymentmethod-list")).status_code, 200)


class GymEndpointTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")
        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.outsider = User.objects.create_user(username="rivalowner", email="o@rival.example", password="x")
        GymMembership.objects.create(gym=self.rival, user=self.outsider, role="owner")
        self.client.force_authenticate(user=self.outsider)

    def test_any_user_could_delete_any_gym(self):
        """Before: DELETE /api/v1/tenants/gyms/<id>/ only needed a login."""
        resp = self.client.delete(reverse("v1:gym-detail", args=[self.gym.id]))
        self.assertIn(resp.status_code, (403, 404, 405))
        self.assertTrue(Gym.objects.filter(pk=self.gym.pk).exists())

    def test_any_user_could_rename_any_gym(self):
        resp = self.client.patch(reverse("v1:gym-detail", args=[self.gym.id]), {"name": "Hacked"})
        self.assertIn(resp.status_code, (403, 404, 405))
        self.gym.refresh_from_db()
        self.assertEqual(self.gym.name, "Ironclad")

    def test_gym_list_shows_only_my_gyms(self):
        resp = self.client.get(reverse("v1:gym-list"))
        names = [g["name"] for g in resp.data.get("results", resp.data)]
        self.assertEqual(names, ["Rival"])

    def test_cannot_read_details_of_a_gym_i_am_not_in(self):
        resp = self.client.get(reverse("v1:gym-detail", args=[self.gym.id]))
        self.assertEqual(resp.status_code, 404)


class MemberAccountTakeoverTests(APITestCase):
    """
    Before: gym staff could set the password (and name / e-mail) of ANY account
    just by "adding a member" with that person's e-mail, even the owner of
    another gym, and then log in as them.
    """

    def setUp(self):
        self.client = APIClient()
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")
        self.front_desk = User.objects.create_user(username="fd", email="fd@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.front_desk, role="front_desk")
        self.victim = User.objects.create_user(
            username="victim", email="victim@rival.example", password="Victim-Original-1", first_name="Real"
        )
        GymMembership.objects.create(gym=self.rival, user=self.victim, role="owner")
        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )
        self.client.force_authenticate(user=self.front_desk)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")

    def test_adding_an_existing_account_as_member_cannot_change_its_password(self):
        resp = self.client.post(
            "/api/v1/members/",
            {
                "email": "victim@rival.example", "first_name": "Hacked", "last_name": "X",
                "password": "Attacker-Pass-1", "plan_id": str(self.plan.id),
            },
        )
        self.victim.refresh_from_db()
        self.assertTrue(self.victim.check_password("Victim-Original-1"))
        self.assertFalse(self.victim.check_password("Attacker-Pass-1"))
        self.assertEqual(self.victim.first_name, "Real")
        self.assertEqual(resp.status_code, 400)

    def test_staff_cannot_reset_password_of_a_member_who_belongs_to_another_gym(self):
        shared = User.objects.create_user(username="shared", email="shared@example.com", password="Shared-Original-1")
        role = GymMembership.objects.create(gym=self.gym, user=shared, role="member")
        GymMembership.objects.create(gym=self.rival, user=shared, role="member")
        resp = self.client.patch(f"/api/v1/members/{role.id}/", {"password": "Attacker-Pass-1"})
        shared.refresh_from_db()
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(shared.check_password("Shared-Original-1"))

    def test_staff_cannot_change_email_of_a_member_who_belongs_to_another_gym(self):
        shared = User.objects.create_user(username="shared", email="shared@example.com", password="x")
        role = GymMembership.objects.create(gym=self.gym, user=shared, role="member")
        GymMembership.objects.create(gym=self.rival, user=shared, role="member")
        resp = self.client.patch(f"/api/v1/members/{role.id}/", {"email": "attacker@example.com"})
        shared.refresh_from_db()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(shared.email, "shared@example.com")

    def test_staff_can_still_manage_their_own_members_account(self):
        own = User.objects.create_user(username="own", email="own@example.com", password="Own-Original-1")
        role = GymMembership.objects.create(gym=self.gym, user=own, role="member")
        resp = self.client.patch(f"/api/v1/members/{role.id}/", {"password": "Own-New-Pass-1"})
        own.refresh_from_db()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(own.check_password("Own-New-Pass-1"))
