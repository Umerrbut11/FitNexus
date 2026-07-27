"""
Tests for the Workouts API (Exercise, WorkoutPlan, WorkoutPlanExercise).
"""

from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.trainers.models import Trainer
from apps.workouts.models import Exercise, WorkoutPlan, WorkoutPlanExercise


class WorkoutsAPITestCase(APITestCase):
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
        self.other_gym_trainer_user = User.objects.create_user(
            username="rivaltrainer", email="trainer@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_trainer_user, role="trainer")
        self.other_gym_trainer = Trainer.objects.create(gym=self.other_gym, user=self.other_gym_trainer_user, bio="")

        self.exercise = Exercise.objects.create(gym=self.gym, name="Barbell Squat", muscle_group="legs")
        self.other_gym_exercise = Exercise.objects.create(
            gym=self.other_gym, name="Bench Press", muscle_group="chest"
        )

        self.plan = WorkoutPlan.objects.create(
            gym=self.gym, name="Beginner Strength", created_by=self.trainer, difficulty_level="beginner"
        )
        self.other_trainer_plan = WorkoutPlan.objects.create(
            gym=self.gym, name="Advanced Power", created_by=self.other_trainer, difficulty_level="advanced"
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:exercise-list"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:exercise-list"))
        self.assertEqual(resp.status_code, 403)

    # --- Exercise catalog: permission boundaries -------------------------------

    def test_owner_can_create_exercise(self):
        self._auth(self.owner)
        resp = self.client.post(reverse("v1:exercise-list"), {"name": "Deadlift", "muscle_group": "back"})
        self.assertEqual(resp.status_code, 201)
        created = Exercise.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_manager_can_create_exercise(self):
        self._auth(self.manager)
        resp = self.client.post(reverse("v1:exercise-list"), {"name": "Overhead Press", "muscle_group": "shoulders"})
        self.assertEqual(resp.status_code, 201)

    def test_trainer_can_create_exercise(self):
        self._auth(self.trainer_user)
        resp = self.client.post(reverse("v1:exercise-list"), {"name": "Pull-Up", "muscle_group": "back"})
        self.assertEqual(resp.status_code, 201)

    def test_front_desk_can_list_exercises_but_not_create(self):
        self._auth(self.front_desk)
        resp = self.client.get(reverse("v1:exercise-list"))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(reverse("v1:exercise-list"), {"name": "Lunge", "muscle_group": "legs"})
        self.assertEqual(resp.status_code, 403)

    def test_member_has_no_access_to_exercises(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:exercise-list"))
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_exercise_name_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(reverse("v1:exercise-list"), {"name": "Barbell Squat", "muscle_group": "legs"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("name", resp.data)

    def test_other_gym_cannot_see_this_gyms_exercises(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:exercise-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(self.other_gym_exercise.id))

    # --- WorkoutPlan: create ---------------------------------------------------

    def test_owner_can_create_plan_for_any_trainer(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "Cutting Phase", "created_by": str(self.other_trainer.id), "difficulty_level": "intermediate"},
        )
        self.assertEqual(resp.status_code, 201)
        created = WorkoutPlan.objects.get(pk=resp.data["id"])
        self.assertEqual(created.created_by_id, self.other_trainer.id)

    def test_trainer_can_create_own_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "Fat Loss Program", "created_by": str(self.trainer.id), "difficulty_level": "beginner"},
        )
        self.assertEqual(resp.status_code, 201)
        created = WorkoutPlan.objects.get(pk=resp.data["id"])
        self.assertEqual(created.created_by_id, self.trainer.id)

    def test_trainer_cannot_create_plan_attributed_to_another_trainer(self):
        self._auth(self.trainer_user)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "Sneaky Plan", "created_by": str(self.other_trainer.id), "difficulty_level": "beginner"},
        )
        self.assertEqual(resp.status_code, 403)

    def test_front_desk_cannot_create_plan(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "FD Plan", "created_by": str(self.trainer.id), "difficulty_level": "beginner"},
        )
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_create_plan(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "Member Plan", "created_by": str(self.trainer.id), "difficulty_level": "beginner"},
        )
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_plan_name_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "Beginner Strength", "created_by": str(self.trainer.id), "difficulty_level": "beginner"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("name", resp.data)

    def test_plan_for_cross_tenant_trainer_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:workoutplan-list"),
            {"name": "Cross Tenant Plan", "created_by": str(self.other_gym_trainer.id), "difficulty_level": "beginner"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("created_by", resp.data)

    # --- WorkoutPlan: read scoping (trainers see ALL plans) ---------------------

    def test_trainer_sees_all_plans_at_gym_not_just_own(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:workoutplan-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 2)

    def test_trainer_can_retrieve_another_trainers_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.get(reverse("v1:workoutplan-detail", args=[self.other_trainer_plan.id]))
        self.assertEqual(resp.status_code, 200)

    # --- WorkoutPlan: ownership-restricted write (the core requirement) ---------

    def test_trainer_can_update_own_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.patch(reverse("v1:workoutplan-detail", args=[self.plan.id]), {"description": "Updated"})
        self.assertEqual(resp.status_code, 200)

    def test_trainer_cannot_update_another_trainers_plan_via_direct_url(self):
        self._auth(self.trainer_user)
        resp = self.client.patch(
            reverse("v1:workoutplan-detail", args=[self.other_trainer_plan.id]), {"description": "Hacked"}
        )
        self.assertEqual(resp.status_code, 403)

    def test_trainer_cannot_delete_another_trainers_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.delete(reverse("v1:workoutplan-detail", args=[self.other_trainer_plan.id]))
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(WorkoutPlan.objects.filter(pk=self.other_trainer_plan.id).exists())

    def test_trainer_can_delete_own_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.delete(reverse("v1:workoutplan-detail", args=[self.plan.id]))
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(WorkoutPlan.objects.filter(pk=self.plan.id).exists())

    def test_trainer_cannot_reassign_own_plan_to_another_trainer(self):
        self._auth(self.trainer_user)
        resp = self.client.patch(
            reverse("v1:workoutplan-detail", args=[self.plan.id]), {"created_by": str(self.other_trainer.id)}
        )
        self.assertEqual(resp.status_code, 403)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.created_by_id, self.trainer.id)

    def test_owner_can_update_any_plan(self):
        self._auth(self.owner)
        resp = self.client.patch(
            reverse("v1:workoutplan-detail", args=[self.other_trainer_plan.id]), {"description": "Staff edit"}
        )
        self.assertEqual(resp.status_code, 200)

    def test_owner_can_reassign_plan_author(self):
        self._auth(self.owner)
        resp = self.client.patch(
            reverse("v1:workoutplan-detail", args=[self.plan.id]), {"created_by": str(self.other_trainer.id)}
        )
        self.assertEqual(resp.status_code, 200)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.created_by_id, self.other_trainer.id)

    def test_front_desk_cannot_update_plan(self):
        self._auth(self.front_desk)
        resp = self.client.patch(reverse("v1:workoutplan-detail", args=[self.plan.id]), {"description": "FD edit"})
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_retrieve_any_plan(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:workoutplan-detail", args=[self.plan.id]))
        self.assertEqual(resp.status_code, 403)

    def test_other_gym_cannot_see_this_gyms_plans(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        self.client.credentials(HTTP_HOST="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:workoutplan-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 0)

    # --- WorkoutPlanExercise: inherits parent ownership --------------------------

    def test_trainer_can_add_exercise_to_own_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.post(
            reverse("v1:workoutplanexercise-list"),
            {"workout_plan": str(self.plan.id), "exercise": str(self.exercise.id), "order": 1, "sets": 3, "reps": "8-12"},
        )
        self.assertEqual(resp.status_code, 201)
        created = WorkoutPlanExercise.objects.get(pk=resp.data["id"])
        self.assertEqual(created.gym_id, self.gym.id)

    def test_trainer_cannot_add_exercise_to_another_trainers_plan(self):
        self._auth(self.trainer_user)
        resp = self.client.post(
            reverse("v1:workoutplanexercise-list"),
            {
                "workout_plan": str(self.other_trainer_plan.id),
                "exercise": str(self.exercise.id),
                "order": 1,
                "sets": 3,
                "reps": "8-12",
            },
        )
        self.assertEqual(resp.status_code, 403)

    def test_trainer_cannot_modify_entry_on_another_trainers_plan_via_direct_url(self):
        entry = WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.other_trainer_plan, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self._auth(self.trainer_user)
        resp = self.client.patch(reverse("v1:workoutplanexercise-detail", args=[entry.id]), {"sets": 5})
        self.assertEqual(resp.status_code, 403)

    def test_trainer_can_modify_entry_on_own_plan(self):
        entry = WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.plan, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self._auth(self.trainer_user)
        resp = self.client.patch(reverse("v1:workoutplanexercise-detail", args=[entry.id]), {"sets": 5})
        self.assertEqual(resp.status_code, 200)

    def test_owner_can_modify_any_plans_exercise_entry(self):
        entry = WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.other_trainer_plan, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:workoutplanexercise-detail", args=[entry.id]), {"sets": 5})
        self.assertEqual(resp.status_code, 200)

    def test_member_cannot_access_workout_plan_exercises(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:workoutplanexercise-list"))
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_order_within_plan_returns_400(self):
        WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.plan, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:workoutplanexercise-list"),
            {"workout_plan": str(self.plan.id), "exercise": str(self.exercise.id), "order": 1, "sets": 5, "reps": "5"},
        )
        self.assertEqual(resp.status_code, 400)
        # Enforced by DRF's auto-generated UniqueTogetherValidator (built
        # from WorkoutPlanExercise's own UniqueConstraint), which reports
        # via non_field_errors rather than a single field key.
        self.assertIn("non_field_errors", resp.data)

    def test_same_exercise_twice_at_different_order_is_allowed(self):
        WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.plan, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:workoutplanexercise-list"),
            {"workout_plan": str(self.plan.id), "exercise": str(self.exercise.id), "order": 2, "sets": 1, "reps": "AMRAP"},
        )
        self.assertEqual(resp.status_code, 201)

    def test_exercise_entry_for_cross_tenant_exercise_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:workoutplanexercise-list"),
            {
                "workout_plan": str(self.plan.id),
                "exercise": str(self.other_gym_exercise.id),
                "order": 1,
                "sets": 3,
                "reps": "10",
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("exercise", resp.data)

    def test_nested_exercise_detail_present_in_plan_response(self):
        WorkoutPlanExercise.objects.create(
            gym=self.gym, workout_plan=self.plan, exercise=self.exercise, order=1, sets=3, reps="10"
        )
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:workoutplan-detail", args=[self.plan.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["exercises"]), 1)
        self.assertEqual(resp.data["exercises"][0]["exercise_detail"]["name"], "Barbell Squat")
