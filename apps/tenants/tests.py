"""
Tests for Tenant Management and Gym Onboarding API (apps.tenants).
"""

from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.tenants.services import create_gym_with_owner, update_gym


class TenantManagementTestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.gym = Gym.objects.create(
            name="Ironclad Fitness",
            slug="ironclad",
            email="contact@ironclad.example",
            currency="PKR",
        )
        self.other_gym = Gym.objects.create(
            name="Apex Studio",
            slug="apex",
            email="contact@apex.example",
            currency="USD",
        )

        self.owner = User.objects.create_user(
            username="owner_user",
            email="owner@ironclad.example",
            password="Password123!",
        )
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner", is_active=True)

        self.member = User.objects.create_user(
            username="member_user",
            email="member@ironclad.example",
            password="Password123!",
        )
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member", is_active=True)

        self.unaffiliated_user = User.objects.create_user(
            username="new_user",
            email="newuser@example.com",
            password="Password123!",
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- Service Unit Tests ---------------------------------------------------

    def test_create_gym_with_owner_service(self):
        gym_data = {
            "name": "Titan Gym",
            "slug": "titan",
            "email": "info@titan.example",
            "business_type": "gym",
            "currency": "USD",
        }
        gym, membership = create_gym_with_owner(gym_data, owner=self.unaffiliated_user)

        self.assertEqual(gym.name, "Titan Gym")
        self.assertEqual(gym.slug, "titan")
        self.assertEqual(membership.gym, gym)
        self.assertEqual(membership.user, self.unaffiliated_user)
        self.assertEqual(membership.role, GymMembership.Role.OWNER)

    def test_update_gym_service(self):
        updated = update_gym(self.gym, {"phone_number": "+923001234567", "website": "https://ironclad.example"})
        self.gym.refresh_from_db()
        self.assertEqual(self.gym.phone_number, "+923001234567")
        self.assertEqual(self.gym.website, "https://ironclad.example")
        self.assertEqual(updated, self.gym)

    # --- Onboarding Endpoints --------------------------------------------------

    def test_onboard_gym_unauthenticated_fails(self):
        resp = self.client.post(
            reverse("v1:tenant-onboard"),
            {
                "name": "Vanguard Fitness",
                "slug": "vanguard",
                "email": "info@vanguard.example",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_onboard_gym_success(self):
        self.client.force_authenticate(user=self.unaffiliated_user)
        payload = {
            "name": "Vanguard Fitness",
            "slug": "vanguard",
            "business_type": "gym",
            "email": "info@vanguard.example",
            "currency": "PKR",
        }
        resp = self.client.post(reverse("v1:tenant-onboard"), payload)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["slug"], "vanguard")

        created_gym = Gym.objects.get(slug="vanguard")
        membership = GymMembership.objects.get(gym=created_gym, user=self.unaffiliated_user)
        self.assertEqual(membership.role, GymMembership.Role.OWNER)

    def test_onboard_gym_via_router_action_success(self):
        self.client.force_authenticate(user=self.unaffiliated_user)
        payload = {
            "name": "Pulse Studio",
            "slug": "pulse",
            "business_type": "yoga_studio",
            "email": "info@pulse.example",
            "currency": "USD",
        }
        resp = self.client.post(reverse("v1:gym-onboard"), payload)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["slug"], "pulse")

    def test_onboard_gym_duplicate_slug_fails(self):
        self.client.force_authenticate(user=self.unaffiliated_user)
        payload = {
            "name": "Ironclad Duplicate",
            "slug": "ironclad",
            "email": "duplicate@example.com",
        }
        resp = self.client.post(reverse("v1:tenant-onboard"), payload)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # --- Profile ("me") Endpoints ----------------------------------------------

    def test_get_current_gym_profile_authenticated(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:tenant-me"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["slug"], "ironclad")
        self.assertEqual(resp.data["role"], "owner")

    def test_get_current_gym_profile_member_role_allowed(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:tenant-me"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["slug"], "ironclad")
        self.assertEqual(resp.data["role"], "member")

    def test_get_current_gym_profile_returns_per_gym_roles(self):
        for role in ("manager", "trainer"):
            user = User.objects.create_user(
                username=f"{role}_user",
                email=f"{role}@ironclad.example",
                password="Password123!",
            )
            GymMembership.objects.create(
                gym=self.gym,
                user=user,
                role=role,
                is_active=True,
            )

            self._auth(user)
            resp = self.client.get(reverse("v1:tenant-me"))

            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertEqual(resp.data["role"], role)

    def test_get_current_gym_profile_unresolved_tenant_fails(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:tenant-me"))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_patch_current_gym_profile_owner_success(self):
        self._auth(self.owner)
        payload = {"phone_number": "+923219876543", "city": "Lahore"}
        resp = self.client.patch(reverse("v1:tenant-me"), payload)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["phone_number"], "+923219876543")
        self.assertEqual(resp.data["city"], "Lahore")

    def test_patch_current_gym_profile_member_role_forbidden(self):
        self._auth(self.member)
        payload = {"phone_number": "+923219876543"}
        resp = self.client.patch(reverse("v1:tenant-me"), payload)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    # --- Gym List and Detail Endpoints ---------------------------------------

    def test_list_gyms_authenticated(self):
        self.client.force_authenticate(user=self.owner)
        resp = self.client.get(reverse("v1:gym-list"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data.get("results", resp.data)
        # Security review 2026-11-28: only the gyms the user belongs to.
        self.assertEqual([g["name"] for g in results], ["Ironclad Fitness"])

    def test_retrieve_gym_detail_authenticated(self):
        self.client.force_authenticate(user=self.owner)
        resp = self.client.get(reverse("v1:gym-detail", args=[self.gym.id]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["name"], "Ironclad Fitness")
