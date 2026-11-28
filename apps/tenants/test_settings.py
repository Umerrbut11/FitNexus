"""Gym settings via /api/v1/tenants/me/ and payment-method details."""

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import PaymentMethod
from apps.tenants.models import Gym

ME = "/api/v1/tenants/me/"


class GymSettingsTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")

        def person(name, role):
            u = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
            GymMembership.objects.create(gym=self.gym, user=u, role=role)
            return u

        self.owner = person("owner", "owner")
        self.manager = person("manager", "manager")
        self.desk = person("desk", "front_desk")
        self.member = person("member", "member")

    def as_(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        c.credentials(HTTP_HOST="ironclad.fitnexus.com")
        return c

    def test_manager_updates_details(self):
        r = self.as_(self.manager).patch(ME, {"name": "Ironclad Gym", "phone_number": "0300 1234567",
                                              "timezone": "Asia/Karachi"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.gym.refresh_from_db()
        self.assertEqual((self.gym.name, self.gym.timezone), ("Ironclad Gym", "Asia/Karachi"))

    def test_nobody_can_switch_the_gym_off_here(self):
        """Before: any manager could PATCH is_active=false and switch the whole gym off."""
        self.as_(self.owner).patch(ME, {"is_active": False}, format="json")
        self.gym.refresh_from_db()
        self.assertTrue(self.gym.is_active)

    def test_only_owner_changes_web_address(self):
        r = self.as_(self.manager).patch(ME, {"slug": "new-address"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.gym.refresh_from_db()
        self.assertEqual(self.gym.slug, "ironclad")
        r = self.as_(self.owner).patch(ME, {"slug": "new-address"}, format="json", HTTP_HOST="ironclad.fitnexus.com")
        self.assertEqual(r.status_code, 200, r.data)

    def test_unknown_time_zone_refused(self):
        r = self.as_(self.owner).patch(ME, {"timezone": "Mars/Olympus"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("timezone", r.data)

    def test_front_desk_and_members_cannot_edit(self):
        for who in (self.desk, self.member):
            self.assertEqual(self.as_(who).patch(ME, {"name": "Hacked"}, format="json").status_code, 403)
        self.gym.refresh_from_db()
        self.assertEqual(self.gym.name, "Ironclad")

    # --- payment methods: only public account details, ever ---
    def test_payment_method_account_details(self):
        r = self.as_(self.owner).post("/api/v1/payment-methods/", {
            "method_type": "bank_transfer", "display_name": "Bank", "provider_metadata": {"account": "Meezan 0123"},
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        rows = self.as_(self.member).get("/api/v1/payment-methods/").data
        rows = rows.get("results", rows)
        self.assertEqual(rows[0]["provider_metadata"], {"account": "Meezan 0123"})

    def test_payment_method_refuses_other_keys(self):
        r = self.as_(self.owner).post("/api/v1/payment-methods/", {
            "method_type": "jazzcash", "display_name": "JC", "provider_metadata": {"integrity_salt": "secret"},
        }, format="json")
        self.assertEqual(r.status_code, 400)

    def test_old_metadata_with_other_keys_is_not_shown(self):
        PaymentMethod.objects.create(gym=self.gym, method_type="jazzcash", display_name="JC",
                                     provider_metadata={"account": "0300", "password": "secret"})
        rows = self.as_(self.member).get("/api/v1/payment-methods/").data
        rows = rows.get("results", rows)
        self.assertNotIn("secret", str(rows))
