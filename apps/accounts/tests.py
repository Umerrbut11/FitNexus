from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class RegistrationAPITests(APITestCase):
    url = reverse("v1:register")

    def registration_data(self, **overrides):
        data = {
            "email": "user@example.com",
            "password": "Fit-Nexus-Strong-77",
            "first_name": "John",
            "last_name": "Doe",
        }
        data.update(overrides)
        return data

    def test_successful_registration(self):
        response = self.client.post(self.url, self.registration_data(), format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["email"], "user@example.com")
        self.assertEqual(response.data["role"], User.Role.MEMBER)
        self.assertTrue(User.objects.filter(email="user@example.com").exists())

    def test_duplicate_email_fails(self):
        self.client.post(self.url, self.registration_data(), format="json")

        response = self.client.post(self.url, self.registration_data(), format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_password_is_hashed(self):
        self.client.post(self.url, self.registration_data(), format="json")

        user = User.objects.get(email="user@example.com")
        self.assertNotEqual(user.password, "Fit-Nexus-Strong-77")
        self.assertTrue(user.check_password("Fit-Nexus-Strong-77"))

    def test_default_role_is_member(self):
        response = self.client.post(self.url, self.registration_data(), format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.get(email="user@example.com").role, User.Role.MEMBER)

    def test_client_provided_elevated_roles_are_ignored(self):
        for role, email in (
            (User.Role.OWNER, "owner@example.com"),
            (User.Role.TRAINER, "trainer@example.com"),
        ):
            with self.subTest(role=role):
                response = self.client.post(
                    self.url,
                    self.registration_data(email=email, role=role),
                    format="json",
                )

                self.assertEqual(response.status_code, status.HTTP_201_CREATED)
                self.assertEqual(User.objects.get(email=email).role, User.Role.MEMBER)

    def test_login_and_refresh_return_jwt_tokens(self):
        User.objects.create_user(
            username="jwt@example.com",
            email="jwt@example.com",
            password="password123",
        )

        login_response = self.client.post(
            "/api/v1/accounts/login/",
            {"email": "jwt@example.com", "password": "password123"},
            format="json",
        )

        self.assertEqual(login_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_response.data)
        self.assertIn("refresh", login_response.data)

        refresh_response = self.client.post(
            "/api/v1/accounts/refresh/",
            {"refresh": login_response.data["refresh"]},
            format="json",
        )

        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh_response.data)

    def test_weak_password_is_refused(self):
        """Security review 2026-11-28: AUTH_PASSWORD_VALIDATORS were not applied on sign-up."""
        from django.core.cache import cache

        cache.clear()  # the sign-up rate limit counts every request
        for weak in ("password123", "12345678901", "short"):
            response = self.client.post(self.url, self.registration_data(password=weak), format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, weak)
            self.assertIn("password", response.data)

