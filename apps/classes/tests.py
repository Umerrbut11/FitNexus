from datetime import date, timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import GymMembership, User
from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.classes.services import generate_sessions_for_schedule
from apps.tenants.models import Gym
from apps.trainers.models import Trainer, TrainerAvailability


class ClassesAPITests(APITestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="ironclad@example.com")
        self.other_gym = Gym.objects.create(name="Other", slug="other", email="other@example.com")

        self.staff_user = User.objects.create(
            username="staff@example.com",
            email="staff@example.com",
        )
        GymMembership.objects.create(
            gym=self.gym,
            user=self.staff_user,
            role=GymMembership.Role.MANAGER,
            is_active=True,
        )
        self.client.force_authenticate(user=self.staff_user)
        self.tenant_headers = {"HTTP_X_TENANT_ID": str(self.gym.pk)}

    def test_class_type_crud(self):
        create_response = self.client.post(
            "/api/v1/classes/types/",
            {
                "name": "Yoga Flow",
                "description": "Morning flow",
                "default_duration_minutes": 60,
                "default_capacity": 20,
                "is_active": True,
            },
            format="json",
            **self.tenant_headers,
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        class_type_id = create_response.data["id"]

        list_response = self.client.get("/api/v1/classes/types/", **self.tenant_headers)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data["results"]), 1)

        detail_url = reverse("v1:class-type-detail", kwargs={"pk": class_type_id})
        retrieve_response = self.client.get(detail_url, **self.tenant_headers)
        self.assertEqual(retrieve_response.status_code, status.HTTP_200_OK)
        self.assertEqual(retrieve_response.data["name"], "Yoga Flow")

        update_response = self.client.patch(
            detail_url,
            {"default_capacity": 25},
            format="json",
            **self.tenant_headers,
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["default_capacity"], 25)

        delete_response = self.client.delete(detail_url, **self.tenant_headers)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(ClassType.objects.for_tenant(self.gym).filter(pk=class_type_id).exists())

    def test_class_type_list_is_tenant_scoped(self):
        ClassType.objects.create(
            gym=self.gym,
            name="Pilates",
            default_duration_minutes=45,
            default_capacity=10,
        )
        ClassType.objects.create(
            gym=self.other_gym,
            name="CrossFit",
            default_duration_minutes=50,
            default_capacity=16,
        )

        response = self.client.get("/api/v1/classes/types/", **self.tenant_headers)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["name"], "Pilates")

    def test_member_role_cannot_create_class_type(self):
        member_user = User.objects.create(
            username="member@example.com",
            email="member@example.com",
        )
        GymMembership.objects.create(
            gym=self.gym,
            user=member_user,
            role=GymMembership.Role.MEMBER,
            is_active=True,
        )
        self.client.force_authenticate(user=member_user)

        response = self.client.post(
            "/api/v1/classes/types/",
            {
                "name": "Spin",
                "default_duration_minutes": 45,
                "default_capacity": 18,
            },
            format="json",
            **self.tenant_headers,
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_user_cannot_create_class_type(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            "/api/v1/classes/types/",
            {
                "name": "Spin",
                "default_duration_minutes": 45,
                "default_capacity": 18,
            },
            format="json",
            **self.tenant_headers,
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_class_session_rejects_cross_tenant_references(self):
        local_class_type = ClassType.objects.create(
            gym=self.gym,
            name="Boxing Basics",
            default_duration_minutes=45,
            default_capacity=12,
        )
        remote_class_type = ClassType.objects.create(
            gym=self.other_gym,
            name="Remote Type",
            default_duration_minutes=45,
            default_capacity=12,
        )
        remote_schedule = ClassSchedule.objects.create(
            gym=self.other_gym,
            class_type=remote_class_type,
            instructor=self.staff_user,
            day_of_week=ClassSchedule.DayOfWeek.MONDAY,
            start_time="08:00:00",
            duration_minutes=45,
            capacity=12,
            recurrence_start_date="2026-01-01",
        )

        response = self.client.post(
            "/api/v1/classes/sessions/",
            {
                "class_type": str(local_class_type.pk),
                "schedule": str(remote_schedule.pk),
                "instructor": self.staff_user.pk,
                "date": "2026-08-01",
                "start_time": "09:00:00",
                "end_time": "10:00:00",
                "capacity": 10,
                "status": ClassSession.Status.SCHEDULED,
                "location": "Studio 1",
                "notes": "",
            },
            format="json",
            **self.tenant_headers,
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("schedule", response.data)

    def test_class_session_create_and_list(self):
        class_type = ClassType.objects.create(
            gym=self.gym,
            name="HIIT",
            default_duration_minutes=30,
            default_capacity=14,
        )
        schedule = ClassSchedule.objects.create(
            gym=self.gym,
            class_type=class_type,
            instructor=self.staff_user,
            day_of_week=ClassSchedule.DayOfWeek.FRIDAY,
            start_time="10:00:00",
            duration_minutes=30,
            capacity=14,
            recurrence_start_date="2026-01-01",
        )

        create_response = self.client.post(
            "/api/v1/classes/sessions/",
            {
                "class_type": str(class_type.pk),
                "schedule": str(schedule.pk),
                "instructor": self.staff_user.pk,
                "date": "2026-08-15",
                "start_time": "10:00:00",
                "end_time": "10:30:00",
                "capacity": 14,
                "status": ClassSession.Status.SCHEDULED,
                "location": "Main Hall",
                "notes": "Bring a mat",
            },
            format="json",
            **self.tenant_headers,
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)

        list_response = self.client.get("/api/v1/classes/sessions/", **self.tenant_headers)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data["results"]), 1)

    def test_class_session_end_time_must_be_after_start_time(self):
        class_type = ClassType.objects.create(
            gym=self.gym,
            name="Mobility",
            default_duration_minutes=30,
            default_capacity=10,
        )

        response = self.client.post(
            "/api/v1/classes/sessions/",
            {
                "class_type": str(class_type.pk),
                "instructor": self.staff_user.pk,
                "date": "2026-08-20",
                "start_time": "10:00:00",
                "end_time": "09:30:00",
                "capacity": 10,
                "status": ClassSession.Status.SCHEDULED,
                "location": "Studio 2",
                "notes": "",
            },
            format="json",
            **self.tenant_headers,
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("end_time", response.data)


class SchedulingAndCalendarAPITests(APITestCase):
    """
    Tests for the Scheduling & Calendar milestone: session generation
    (apps.classes.services.generate_sessions_for_schedule), the
    generate-sessions action, the Calendar endpoint, and the
    non-blocking trainer-availability informational field.
    """

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad-sched", email="ironclad-sched@example.com")
        self.other_gym = Gym.objects.create(name="Other", slug="other-sched", email="other-sched@example.com")

        self.owner = User.objects.create(username="owner@example.com", email="owner@example.com")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role=GymMembership.Role.OWNER, is_active=True)

        self.member = User.objects.create(username="member@example.com", email="member@example.com")
        GymMembership.objects.create(gym=self.gym, user=self.member, role=GymMembership.Role.MEMBER, is_active=True)

        self.instructor = User.objects.create(username="instructor@example.com", email="instructor@example.com")
        GymMembership.objects.create(
            gym=self.gym, user=self.instructor, role=GymMembership.Role.TRAINER, is_active=True
        )

        self.other_gym_owner = User.objects.create(username="rivalowner@example.com", email="rivalowner@example.com")
        GymMembership.objects.create(
            gym=self.other_gym, user=self.other_gym_owner, role=GymMembership.Role.OWNER, is_active=True
        )

        self.client.force_authenticate(user=self.owner)
        self.tenant_headers = {"HTTP_X_TENANT_ID": str(self.gym.pk)}
        self.other_tenant_headers = {"HTTP_X_TENANT_ID": str(self.other_gym.pk)}

        self.class_type = ClassType.objects.create(
            gym=self.gym, name="Pilates", default_duration_minutes=45, default_capacity=15
        )

        monday_offset = (0 - date.today().weekday()) % 7
        self.first_monday = date.today() + timedelta(days=monday_offset)
        self.schedule = ClassSchedule.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=self.instructor,
            day_of_week=ClassSchedule.DayOfWeek.MONDAY,
            start_time="10:00:00",
            duration_minutes=45,
            capacity=15,
            recurrence_start_date=self.first_monday,
            recurrence_end_date=self.first_monday + timedelta(weeks=3),
        )

    # --- generate_sessions action --------------------------------------------

    def test_generate_sessions_creates_expected_count(self):
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        response = self.client.post(url, {}, format="json", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["created_count"], 4)
        self.assertEqual(len(response.data["sessions"]), 4)
        for session in response.data["sessions"]:
            self.assertEqual(session["start_time"], "10:00:00")

    def test_generate_sessions_is_idempotent(self):
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        first = self.client.post(url, {}, format="json", **self.tenant_headers)
        self.assertEqual(first.data["created_count"], 4)
        second = self.client.post(url, {}, format="json", **self.tenant_headers)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.data["created_count"], 0)
        self.assertEqual(ClassSession.objects.for_tenant(self.gym).filter(schedule=self.schedule).count(), 4)

    def test_generate_sessions_respects_until_date(self):
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        until = str(self.first_monday + timedelta(weeks=1))
        response = self.client.post(url, {"until_date": until}, format="json", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["created_count"], 2)

    def test_generate_sessions_invalid_until_date_returns_400(self):
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        response = self.client.post(url, {"until_date": "not-a-date"}, format="json", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_member_cannot_generate_sessions(self):
        self.client.force_authenticate(user=self.member)
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        response = self.client.post(url, {}, format="json", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_cannot_generate_sessions_for_cross_tenant_schedule(self):
        self.client.force_authenticate(user=self.other_gym_owner)
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        response = self.client.post(url, {}, format="json", **self.other_tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_generate_sessions_never_duplicates_against_manually_created_session(self):
        # A session already exists (e.g. manually created) for one of
        # the schedule's Mondays -- generation must not duplicate it.
        ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            schedule=self.schedule,
            instructor=self.instructor,
            date=self.first_monday,
            start_time="10:00:00",
            end_time="10:45:00",
            capacity=15,
            status=ClassSession.Status.SCHEDULED,
        )
        url = f"/api/v1/classes/schedules/{self.schedule.pk}/generate-sessions/"
        response = self.client.post(url, {}, format="json", **self.tenant_headers)
        self.assertEqual(response.data["created_count"], 3)
        self.assertEqual(ClassSession.objects.for_tenant(self.gym).filter(schedule=self.schedule).count(), 4)

    # --- Calendar endpoint -----------------------------------------------------

    def test_calendar_returns_generated_sessions_in_range(self):
        generate_sessions_for_schedule(self.schedule)
        response = self.client.get(
            "/api/v1/classes/calendar/",
            {"start_date": str(self.first_monday), "end_date": str(self.first_monday + timedelta(weeks=4))},
            **self.tenant_headers,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["session_count"], 4)

    def test_calendar_default_range_when_no_params_given(self):
        response = self.client.get("/api/v1/classes/calendar/", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("start_date", response.data)
        self.assertIn("end_date", response.data)

    def test_calendar_filters_by_instructor(self):
        generate_sessions_for_schedule(self.schedule)
        other_instructor = User.objects.create(username="other-inst@example.com", email="other-inst@example.com")
        GymMembership.objects.create(
            gym=self.gym, user=other_instructor, role=GymMembership.Role.TRAINER, is_active=True
        )
        ClassSession.objects.create(
            gym=self.gym,
            class_type=self.class_type,
            instructor=other_instructor,
            date=self.first_monday,
            start_time="14:00:00",
            end_time="15:00:00",
            capacity=10,
            status=ClassSession.Status.SCHEDULED,
        )
        response = self.client.get(
            "/api/v1/classes/calendar/", {"instructor": str(self.instructor.pk)}, **self.tenant_headers
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(all(s["instructor"] == self.instructor.pk for s in response.data["sessions"]))

    def test_calendar_filters_by_class_type(self):
        generate_sessions_for_schedule(self.schedule)
        other_type = ClassType.objects.create(
            gym=self.gym, name="Spin", default_duration_minutes=45, default_capacity=12
        )
        ClassSession.objects.create(
            gym=self.gym,
            class_type=other_type,
            instructor=self.instructor,
            date=self.first_monday,
            start_time="16:00:00",
            end_time="17:00:00",
            capacity=12,
            status=ClassSession.Status.SCHEDULED,
        )
        response = self.client.get(
            "/api/v1/classes/calendar/", {"class_type": str(self.class_type.pk)}, **self.tenant_headers
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(all(s["class_type"] == self.class_type.pk for s in response.data["sessions"]))

    def test_calendar_filters_by_status(self):
        generate_sessions_for_schedule(self.schedule)
        response = self.client.get("/api/v1/classes/calendar/", {"status": "cancelled"}, **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["session_count"], 0)

    def test_calendar_invalid_date_returns_400(self):
        response = self.client.get("/api/v1/classes/calendar/", {"start_date": "not-a-date"}, **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_calendar_end_before_start_returns_400(self):
        response = self.client.get(
            "/api/v1/classes/calendar/",
            {"start_date": "2026-06-01", "end_date": "2026-01-01"},
            **self.tenant_headers,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_calendar_range_too_large_returns_400(self):
        response = self.client.get(
            "/api/v1/classes/calendar/",
            {"start_date": "2026-01-01", "end_date": "2027-06-01"},
            **self.tenant_headers,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_member_cannot_access_calendar(self):
        self.client.force_authenticate(user=self.member)
        response = self.client.get("/api/v1/classes/calendar/", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_cannot_access_calendar(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/v1/classes/calendar/", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_calendar_tenant_isolation(self):
        generate_sessions_for_schedule(self.schedule)
        self.client.force_authenticate(user=self.other_gym_owner)
        response = self.client.get("/api/v1/classes/calendar/", **self.other_tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["session_count"], 0)

    # --- non-blocking availability field -----------------------------------------

    def test_within_trainer_availability_is_none_without_trainer_profile(self):
        generate_sessions_for_schedule(self.schedule)
        response = self.client.get("/api/v1/classes/sessions/", **self.tenant_headers)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["results"][0]["within_trainer_availability"])

    def test_within_trainer_availability_true_when_covered(self):
        trainer = Trainer.objects.create(gym=self.gym, user=self.instructor, bio="")
        TrainerAvailability.objects.create(
            gym=self.gym, trainer=trainer, day_of_week=0, start_time="08:00:00", end_time="12:00:00"
        )
        generate_sessions_for_schedule(self.schedule)
        response = self.client.get("/api/v1/classes/sessions/", **self.tenant_headers)
        self.assertTrue(response.data["results"][0]["within_trainer_availability"])

    def test_within_trainer_availability_false_when_not_covered(self):
        trainer = Trainer.objects.create(gym=self.gym, user=self.instructor, bio="")
        TrainerAvailability.objects.create(
            gym=self.gym, trainer=trainer, day_of_week=0, start_time="14:00:00", end_time="18:00:00"
        )
        generate_sessions_for_schedule(self.schedule)
        response = self.client.get("/api/v1/classes/sessions/", **self.tenant_headers)
        self.assertFalse(response.data["results"][0]["within_trainer_availability"])

    def test_schedule_creation_not_blocked_by_missing_availability(self):
        """
        Core assertion for the approved non-blocking design: creating
        a schedule/session for an instructor with NO TrainerAvailability
        data must still succeed (this is what keeps the 5 pre-existing
        cross-milestone test files, none of which set up
        TrainerAvailability, passing unchanged).
        """
        response = self.client.post(
            "/api/v1/classes/schedules/",
            {
                "class_type": str(self.class_type.pk),
                "instructor": self.instructor.pk,
                "day_of_week": ClassSchedule.DayOfWeek.TUESDAY,
                "start_time": "09:00:00",
                "duration_minutes": 60,
                "capacity": 10,
                "recurrence_start_date": str(self.first_monday),
            },
            format="json",
            **self.tenant_headers,
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    # --- query efficiency regression guard ----------------------------------------

    def test_calendar_query_count_does_not_scale_with_session_count(self):
        for i in range(20):
            ClassSession.objects.create(
                gym=self.gym,
                class_type=self.class_type,
                instructor=self.instructor,
                date=self.first_monday + timedelta(days=100 + i),
                start_time="09:00:00",
                end_time="10:00:00",
                capacity=10,
                status=ClassSession.Status.SCHEDULED,
            )
        with CaptureQueriesContext(connection) as small_ctx:
            self.client.get(
                "/api/v1/classes/calendar/",
                {"start_date": str(self.first_monday + timedelta(days=100)), "end_date": str(self.first_monday + timedelta(days=104))},
                **self.tenant_headers,
            )
        small_count = len(small_ctx.captured_queries)

        with CaptureQueriesContext(connection) as large_ctx:
            self.client.get(
                "/api/v1/classes/calendar/",
                {"start_date": str(self.first_monday + timedelta(days=100)), "end_date": str(self.first_monday + timedelta(days=119))},
                **self.tenant_headers,
            )
        large_count = len(large_ctx.captured_queries)

        self.assertEqual(
            small_count,
            large_count,
            f"Query count grew with session count ({small_count} -> {large_count}): N+1 regression likely.",
        )
