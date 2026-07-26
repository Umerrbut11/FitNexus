"""
Tests for the Trainers API (Trainer, Certification, TrainerAvailability
viewsets).
"""

from datetime import date, time, timedelta

from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.trainers.models import Certification, Trainer, TrainerAvailability


class TrainersAPITestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")

        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")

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

        self.trainer = Trainer.objects.create(gym=self.gym, user=self.member, bio="", specialties="Yoga")
        self.other_trainer = Trainer.objects.create(gym=self.gym, user=self.other_member, bio="", specialties="HIIT")

        self.other_gym_trainer = Trainer.objects.create(
            gym=self.other_gym, user=self.other_gym_owner, bio="", specialties="Boxing"
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:trainer-list"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:trainer-list"))
        self.assertEqual(resp.status_code, 403)

    # --- staff vs self read scoping (Trainer) -----------------------------------

    def test_owner_sees_all_trainers_at_gym(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:trainer-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 2)

    def test_member_sees_only_own_trainer_profile(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:trainer-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(self.trainer.id))

    def test_member_can_retrieve_own_trainer_profile(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:trainer-detail", args=[self.trainer.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["id"], str(self.trainer.id))

    def test_member_cannot_retrieve_another_trainers_profile(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:trainer-detail", args=[self.other_trainer.id]))
        self.assertEqual(resp.status_code, 404)

    def test_other_gym_owner_cannot_see_this_gyms_trainers(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:trainer-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(self.other_gym_trainer.id))

    # --- write access (staff only) -----------------------------------------------

    def test_owner_can_create_trainer(self):
        new_user = User.objects.create_user(username="newtrainer", email="newtrainer@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=new_user, role="member")
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-list"),
            {"user": str(new_user.id), "bio": "New trainer", "specialties": "CrossFit", "years_of_experience": 3},
        )
        self.assertEqual(resp.status_code, 201)
        created = Trainer.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_member_cannot_create_trainer(self):
        new_user = User.objects.create_user(
            username="newtrainer2", email="newtrainer2@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=new_user, role="member")
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:trainer-list"),
            {"user": str(new_user.id), "bio": "New trainer", "specialties": "CrossFit"},
        )
        self.assertEqual(resp.status_code, 403)

    def test_trainer_for_user_outside_gym_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-list"),
            {"user": str(self.other_gym_owner.id), "bio": "", "specialties": ""},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("user", resp.data)

    def test_duplicate_trainer_for_same_user_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-list"),
            {"user": str(self.member.id), "bio": "", "specialties": ""},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("user", resp.data)

    def test_owner_can_update_trainer(self):
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:trainer-detail", args=[self.trainer.id]), {"bio": "Updated bio"})
        self.assertEqual(resp.status_code, 200)
        self.trainer.refresh_from_db()
        self.assertEqual(self.trainer.bio, "Updated bio")

    def test_non_owner_cannot_update_another_trainers_profile(self):
        # TrainerViewSet's write actions require Owner/Manager unconditionally
        # (see get_permissions()) — there is no self-service write path, even
        # for a trainer updating their own profile. The role check denies
        # this before object-level queryset scoping is ever reached, so the
        # correct result is 403, not a queryset-scoped 404.
        self._auth(self.other_member)
        resp = self.client.patch(reverse("v1:trainer-detail", args=[self.trainer.id]), {"bio": "Hacked bio"})
        self.assertEqual(resp.status_code, 403)

    def test_owner_can_delete_trainer(self):
        delete_user = User.objects.create_user(
            username="deletetrainer", email="deletetrainer@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=delete_user, role="member")
        trainer = Trainer.objects.create(gym=self.gym, user=delete_user, bio="")
        self._auth(self.owner)
        resp = self.client.delete(reverse("v1:trainer-detail", args=[trainer.id]))
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(Trainer.objects.filter(pk=trainer.id).exists())

    # --- Certification CRUD (staff) ------------------------------------------------

    def test_owner_can_list_certifications(self):
        Certification.objects.create(
            gym=self.gym, trainer=self.trainer, name="NASM CPT", issued_date=date.today() - timedelta(days=30)
        )
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:certification-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)

    def test_owner_can_retrieve_certification(self):
        cert = Certification.objects.create(
            gym=self.gym, trainer=self.trainer, name="NASM CPT", issued_date=date.today() - timedelta(days=30)
        )
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:certification-detail", args=[cert.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["id"], str(cert.id))

    def test_owner_can_create_certification(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:certification-list"),
            {
                "trainer": str(self.trainer.id),
                "name": "NASM CPT",
                "issuing_body": "NASM",
                "issued_date": str(date.today() - timedelta(days=30)),
            },
        )
        self.assertEqual(resp.status_code, 201)
        created = Certification.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_owner_can_update_certification(self):
        cert = Certification.objects.create(
            gym=self.gym, trainer=self.trainer, name="NASM CPT", issued_date=date.today() - timedelta(days=30)
        )
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:certification-detail", args=[cert.id]), {"issuing_body": "NASM"})
        self.assertEqual(resp.status_code, 200)
        cert.refresh_from_db()
        self.assertEqual(cert.issuing_body, "NASM")

    def test_owner_can_delete_certification(self):
        cert = Certification.objects.create(
            gym=self.gym, trainer=self.trainer, name="NASM CPT", issued_date=date.today() - timedelta(days=30)
        )
        self._auth(self.owner)
        resp = self.client.delete(reverse("v1:certification-detail", args=[cert.id]))
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(Certification.objects.filter(pk=cert.id).exists())

    def test_non_owner_cannot_modify_another_trainers_certification(self):
        cert = Certification.objects.create(
            gym=self.gym, trainer=self.other_trainer, name="NASM CPT", issued_date=date.today() - timedelta(days=30)
        )
        self._auth(self.member)
        resp = self.client.patch(reverse("v1:certification-detail", args=[cert.id]), {"issuing_body": "NASM"})
        self.assertEqual(resp.status_code, 403)

    def test_certification_for_cross_tenant_trainer_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:certification-list"),
            {
                "trainer": str(self.other_gym_trainer.id),
                "name": "NASM CPT",
                "issued_date": str(date.today() - timedelta(days=30)),
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("trainer", resp.data)

    def test_certification_expiry_before_issued_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:certification-list"),
            {
                "trainer": str(self.trainer.id),
                "name": "NASM CPT",
                "issued_date": str(date.today()),
                "expiry_date": str(date.today() - timedelta(days=1)),
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("expiry_date", resp.data)

    def test_duplicate_certification_same_trainer_name_issued_date_returns_400(self):
        Certification.objects.create(
            gym=self.gym, trainer=self.trainer, name="NASM CPT", issued_date=date.today() - timedelta(days=30)
        )
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:certification-list"),
            {
                "trainer": str(self.trainer.id),
                "name": "NASM CPT",
                "issued_date": str(date.today() - timedelta(days=30)),
            },
        )
        self.assertEqual(resp.status_code, 400)

    # --- TrainerAvailability CRUD (staff) --------------------------------------------

    def test_owner_can_list_availability(self):
        TrainerAvailability.objects.create(
            gym=self.gym, trainer=self.trainer, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
        )
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:trainer-availability-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)

    def test_owner_can_retrieve_availability(self):
        slot = TrainerAvailability.objects.create(
            gym=self.gym, trainer=self.trainer, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
        )
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:trainer-availability-detail", args=[slot.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["id"], str(slot.id))

    def test_owner_can_create_availability(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-availability-list"),
            {"trainer": str(self.trainer.id), "day_of_week": 0, "start_time": "09:00:00", "end_time": "12:00:00"},
        )
        self.assertEqual(resp.status_code, 201)
        created = TrainerAvailability.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_owner_can_update_availability(self):
        slot = TrainerAvailability.objects.create(
            gym=self.gym, trainer=self.trainer, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
        )
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:trainer-availability-detail", args=[slot.id]), {"end_time": "13:00:00"})
        self.assertEqual(resp.status_code, 200)
        slot.refresh_from_db()
        self.assertEqual(str(slot.end_time), "13:00:00")

    def test_owner_can_delete_availability(self):
        slot = TrainerAvailability.objects.create(
            gym=self.gym, trainer=self.trainer, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
        )
        self._auth(self.owner)
        resp = self.client.delete(reverse("v1:trainer-availability-detail", args=[slot.id]))
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(TrainerAvailability.objects.filter(pk=slot.id).exists())

    def test_invalid_time_range_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-availability-list"),
            {"trainer": str(self.trainer.id), "day_of_week": 0, "start_time": "12:00:00", "end_time": "09:00:00"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("end_time", resp.data)

    def test_availability_for_cross_tenant_trainer_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-availability-list"),
            {
                "trainer": str(self.other_gym_trainer.id),
                "day_of_week": 0,
                "start_time": "09:00:00",
                "end_time": "12:00:00",
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("trainer", resp.data)

    def test_duplicate_availability_same_trainer_day_start_returns_400(self):
        TrainerAvailability.objects.create(
            gym=self.gym, trainer=self.trainer, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
        )
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:trainer-availability-list"),
            {"trainer": str(self.trainer.id), "day_of_week": 0, "start_time": "09:00:00", "end_time": "10:00:00"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_non_owner_cannot_modify_another_trainers_availability(self):
        slot = TrainerAvailability.objects.create(
            gym=self.gym, trainer=self.other_trainer, day_of_week=0, start_time=time(9, 0), end_time=time(12, 0)
        )
        self._auth(self.member)
        resp = self.client.patch(reverse("v1:trainer-availability-detail", args=[slot.id]), {"end_time": "13:00:00"})
        self.assertEqual(resp.status_code, 403)