"""Team management: /api/v1/tenants/staff/."""

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.trainers.models import Trainer

URL = "/api/v1/tenants/staff/"
STRONG = "Team-Strong-2026!"


class StaffManagementTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")

        def person(name, gym, role, password="x"):
            u = User.objects.create_user(username=name, email=f"{name}@example.com", password=password)
            m = GymMembership.objects.create(gym=gym, user=u, role=role)
            return u, m

        self.owner, self.owner_m = person("owner", self.gym, "owner")
        self.manager, self.manager_m = person("manager", self.gym, "manager")
        self.desk, self.desk_m = person("desk", self.gym, "front_desk")
        self.member, self.member_m = person("member", self.gym, "member")
        self.rival_owner, _ = person("rivalowner", self.rival, "owner", password="their-own")

    def as_(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        c.credentials(HTTP_HOST="ironclad.fitnexus.com")
        return c

    def add(self, who, **data):
        body = {"first_name": "New", "email": "new@example.com", "password": STRONG, "role": "front_desk", **data}
        return self.as_(who).post(URL, body, format="json")

    # --- adding ---
    def test_owner_adds_manager_with_new_login(self):
        r = self.add(self.owner, role="manager", first_name="Sana", last_name="Iqbal")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["name"], "Sana Iqbal")
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.check_password(STRONG))
        self.assertTrue(GymMembership.objects.filter(gym=self.gym, user=user, role="manager", is_active=True).exists())

    def test_adding_a_trainer_also_creates_trainer_profile(self):
        r = self.add(self.manager, role="trainer")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(Trainer.objects.filter(gym=self.gym, user__email="new@example.com").exists())

    def test_manager_cannot_add_manager_and_front_desk_cannot_add_anyone(self):
        self.assertEqual(self.add(self.manager, role="manager").status_code, 400)
        self.assertEqual(self.add(self.desk).status_code, 403)
        self.assertEqual(self.add(self.member).status_code, 403)
        self.assertEqual(self.add(self.owner, role="owner").status_code, 400)
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    def test_new_login_needs_strong_password(self):
        self.assertEqual(self.add(self.owner, password="").status_code, 400)
        self.assertEqual(self.add(self.owner, password="12345678").status_code, 400)

    def test_existing_account_linked_without_touching_password(self):
        """Attack: 'add' another gym's owner with a new password to take over their account."""
        self.assertEqual(self.add(self.owner, email="rivalowner@example.com").status_code, 400)
        r = self.add(self.owner, email="rivalowner@example.com", password="")
        self.assertEqual(r.status_code, 201, r.data)
        self.rival_owner.refresh_from_db()
        self.assertTrue(self.rival_owner.check_password("their-own"))
        self.assertTrue(GymMembership.objects.filter(gym=self.rival, user=self.rival_owner, role="owner").exists())

    def test_active_member_or_existing_staff_refused(self):
        self.assertEqual(self.add(self.owner, email="member@example.com", password="").status_code, 400)
        self.assertEqual(self.add(self.owner, email="desk@example.com", password="").status_code, 400)

    # --- listing ---
    def test_list_excludes_members_and_other_gyms(self):
        emails = {r["email"] for r in self.as_(self.owner).get(URL).data}
        self.assertEqual(emails, {"owner@example.com", "manager@example.com", "desk@example.com"})

    def test_include_inactive(self):
        self.as_(self.owner).delete(f"{URL}{self.desk_m.id}/")
        self.assertNotIn("desk@example.com", {r["email"] for r in self.as_(self.owner).get(URL).data})
        rows = self.as_(self.owner).get(URL + "?include_inactive=true").data
        self.assertIn("desk@example.com", {r["email"] for r in rows})

    # --- changing / removing ---
    def test_owner_changes_role_and_removes_and_restores(self):
        c = self.as_(self.owner)
        r = c.patch(f"{URL}{self.desk_m.id}/", {"role": "manager"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["role"], "manager")
        self.assertEqual(c.delete(f"{URL}{self.desk_m.id}/").status_code, 204)
        self.desk_m.refresh_from_db()
        self.assertFalse(self.desk_m.is_active)
        self.assertTrue(User.objects.filter(pk=self.desk.pk).exists())  # nothing erased
        self.assertEqual(c.patch(f"{URL}{self.desk_m.id}/", {"is_active": True}, format="json").status_code, 200)

    def test_manager_cannot_touch_other_managers_or_owner(self):
        other_mgr = User.objects.create_user(username="m2", email="m2@example.com", password="x")
        m2 = GymMembership.objects.create(gym=self.gym, user=other_mgr, role="manager")
        c = self.as_(self.manager)
        self.assertEqual(c.delete(f"{URL}{m2.id}/").status_code, 403)
        self.assertEqual(c.delete(f"{URL}{self.owner_m.id}/").status_code, 403)
        self.assertEqual(c.patch(f"{URL}{self.desk_m.id}/", {"role": "manager"}, format="json").status_code, 400)

    def test_nobody_can_change_own_access_or_remove_an_owner(self):
        self.assertEqual(self.as_(self.owner).delete(f"{URL}{self.owner_m.id}/").status_code, 403)
        self.assertEqual(self.as_(self.manager).patch(f"{URL}{self.manager_m.id}/", {"role": "trainer"},
                                                      format="json").status_code, 403)

    def test_members_are_not_managed_here_and_other_gyms_unreachable(self):
        self.assertEqual(self.as_(self.owner).delete(f"{URL}{self.member_m.id}/").status_code, 404)
        rival_m = GymMembership.objects.get(user=self.rival_owner)
        self.assertEqual(self.as_(self.owner).delete(f"{URL}{rival_m.id}/").status_code, 404)
