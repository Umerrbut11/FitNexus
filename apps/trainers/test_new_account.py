"""POST /api/v1/trainers/new-account/ — add a trainer by name and e-mail."""

from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.trainers.models import Trainer

URL = "/api/v1/trainers/new-account/"
STRONG = "Coach-Strong-2026!"


class NewTrainerAccountTests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")
        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")
        self.desk = User.objects.create_user(username="desk", email="desk@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.desk, role="front_desk")
        self.member = User.objects.create_user(username="m", email="m@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.rival_owner = User.objects.create_user(username="ro", email="boss@rival.example", password="old-pass")
        GymMembership.objects.create(gym=self.rival, user=self.rival_owner, role="owner")
        self.client = APIClient()

    def post(self, who, **data):
        self.client.force_authenticate(user=who)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        return self.client.post(URL, data, format="json")

    def test_owner_creates_new_trainer_with_login(self):
        r = self.post(self.owner, first_name="Sara", last_name="Ali", email="Sara@Example.com", password=STRONG,
                      specialties="Yoga", years_of_experience=3)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["user_name"], "Sara Ali")
        user = User.objects.get(email="sara@example.com")
        self.assertTrue(user.check_password(STRONG))
        self.assertTrue(GymMembership.objects.filter(gym=self.gym, user=user, role="trainer", is_active=True).exists())
        self.assertTrue(Trainer.objects.filter(gym=self.gym, user=user, specialties="Yoga").exists())

    def test_new_trainer_needs_strong_password(self):
        self.assertEqual(self.post(self.owner, first_name="A", email="a@x.com").status_code, 400)
        r = self.post(self.owner, first_name="A", email="a@x.com", password="12345678")
        self.assertEqual(r.status_code, 400)
        self.assertIn("password", r.data)

    def test_existing_account_is_linked_but_password_never_set(self):
        """Attack: 'add' another gym's owner as trainer with a new password to take over their account."""
        r = self.post(self.owner, first_name="X", email="boss@rival.example", password=STRONG)
        self.assertEqual(r.status_code, 400)
        self.rival_owner.refresh_from_db()
        self.assertTrue(self.rival_owner.check_password("old-pass"))
        # Without a password it is linked; their password and other gym are untouched.
        r = self.post(self.owner, first_name="X", email="boss@rival.example")
        self.assertEqual(r.status_code, 201, r.data)
        self.rival_owner.refresh_from_db()
        self.assertTrue(self.rival_owner.check_password("old-pass"))
        self.assertTrue(GymMembership.objects.filter(gym=self.rival, user=self.rival_owner, role="owner").exists())

    def test_existing_staff_member_gets_profile_and_keeps_role(self):
        r = self.post(self.owner, first_name="Desk", email="desk@ironclad.example")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(GymMembership.objects.filter(gym=self.gym, user=self.desk, role="front_desk").exists())

    def test_active_member_cannot_be_turned_into_trainer_here(self):
        r = self.post(self.owner, first_name="M", email="m@ironclad.example")
        self.assertEqual(r.status_code, 400)
        self.assertIn("email", r.data)

    def test_no_duplicate_profile(self):
        self.post(self.owner, first_name="Desk", email="desk@ironclad.example")
        self.assertEqual(self.post(self.owner, first_name="Desk", email="desk@ironclad.example").status_code, 400)

    def test_only_owner_or_manager(self):
        self.assertEqual(self.post(self.desk, first_name="A", email="new@x.com", password=STRONG).status_code, 403)
        self.assertEqual(self.post(self.member, first_name="A", email="new@x.com", password=STRONG).status_code, 403)
        self.assertFalse(User.objects.filter(email="new@x.com").exists())
