from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import GymMembership, User
from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.tenants.models import Gym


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
