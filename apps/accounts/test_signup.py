"""New gym sign-up: POST /api/v1/accounts/web/signup/."""

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.cookie_auth import ACCESS_COOKIE
from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC)
class SignupTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.get(reverse("web-signup"))
        self.csrf = self.client.cookies["csrftoken"].value

    def signup(self, csrf=True, **overrides):
        body = {"first_name": "Umer", "last_name": "Butt", "email": "Umer@Example.com", "password": "Owner-Strong-2026!",
                "gym_name": "Iron Gym", "gym_slug": "iron-gym", "gym_city": "Multan", **overrides}
        headers = {"HTTP_X_CSRFTOKEN": self.csrf} if csrf else {}
        return self.client.post(reverse("v1:web-auth-signup"), body, format="json", **headers)

    def test_creates_owner_gym_and_logs_in(self):
        r = self.signup()
        self.assertEqual(r.status_code, 201, r.data)
        user = User.objects.get(email="umer@example.com")
        gym = Gym.objects.get(slug="iron-gym")
        self.assertEqual(r.data["gym_id"], str(gym.id))
        self.assertTrue(GymMembership.objects.filter(gym=gym, user=user, role="owner", is_active=True).exists())
        self.assertEqual(gym.timezone, "Asia/Karachi")
        self.assertEqual(gym.email, "umer@example.com")
        self.assertTrue(r.cookies[ACCESS_COOKIE]["httponly"])
        self.assertNotIn("access", r.data)
        # Logged in straight away: can read their gym.
        me = self.client.get("/api/v1/tenants/me/", HTTP_X_TENANT_ID=str(gym.id))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["role"], "owner")

    def test_existing_email_refused_and_nothing_created(self):
        User.objects.create_user(username="x", email="umer@example.com", password="their-own-pass")
        r = self.signup()
        self.assertEqual(r.status_code, 400)
        self.assertIn("email", r.data)
        self.assertFalse(Gym.objects.exists())
        self.assertTrue(User.objects.get(email="umer@example.com").check_password("their-own-pass"))

    def test_taken_reserved_or_bad_web_address_refused(self):
        Gym.objects.create(name="Other", slug="iron-gym", email="o@x.com")
        for slug in ("iron-gym", "admin", "Iron_Gym", "-x", "a b"):
            r = self.signup(gym_slug=slug)
            self.assertEqual(r.status_code, 400, slug)
            self.assertIn("gym_slug", r.data, slug)
        self.assertFalse(User.objects.filter(email="umer@example.com").exists())

    def test_weak_password_refused(self):
        r = self.signup(password="12345678")
        self.assertEqual(r.status_code, 400)
        self.assertIn("password", r.data)
        self.assertFalse(Gym.objects.exists())

    def test_gym_email_already_used_by_another_gym(self):
        Gym.objects.create(name="Other", slug="other", email="umer@example.com")
        r = self.signup()
        self.assertEqual(r.status_code, 400)
        self.assertIn("gym_email", r.data)
        self.assertFalse(User.objects.filter(email="umer@example.com").exists())

    def test_csrf_required(self):
        self.assertEqual(self.signup(csrf=False).status_code, 403)
        self.assertFalse(User.objects.exists())

    def test_login_page_links_to_signup(self):
        self.assertContains(APIClient().get(reverse("web-login")), reverse("web-signup"))
