"""The web app pages: each renders, sets the CSRF cookie, has its script and a sidebar link."""

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym

PAGES = [
    # (url name, title, script)
    ("trainers-page", "Trainers", "js/trainers.js"),
    ("classes-page", "Classes", "js/classes.js"),
    ("bookings-page", "Bookings", "js/bookings.js"),
    ("attendance-page", "Attendance", "js/attendance.js"),
    ("memberships-page", "Memberships", "js/plans.js"),
    ("reports-page", "Reports", "js/reports.js"),
    ("notifications-page", "Notifications", "js/notifications.js"),
    ("team-page", "Team", "js/team.js"),
    ("settings-page", "Settings", "js/settings.js"),
    ("workouts-page", "Workouts", "js/workouts.js"),
]


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)
class WebPagesTests(APITestCase):
    def test_every_page_renders_with_title_script_and_csrf_cookie(self):
        for name, title, script in PAGES:
            with self.subTest(page=name):
                response = APIClient().get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f"<title>{title} | FitNexus</title>", html=False)
                self.assertContains(response, f'<div class="topbar-page-title">{title}</div>')
                self.assertContains(response, script)
                self.assertContains(response, 'class="d-flex flex-column min-vh-100 app-shell-body"')
                self.assertIn("csrftoken", response.cookies)

    def test_sidebar_links_to_every_page_and_marks_the_current_one(self):
        response = APIClient().get(reverse("bookings-page"))
        for name, _, _ in PAGES:
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertContains(response, 'data-nav-page="bookings"')
        self.assertNotContains(response, "#trainers")  # old placeholder anchors are gone

    def test_pages_contain_no_data_server_side(self):
        """Pages are empty shells; data only comes from the API after login."""
        gym = Gym.objects.create(name="Secret Gym", slug="secret", email="s@secret.example")
        User.objects.create_user(username="x", email="private@secret.example", password="x")
        response = APIClient().get(reverse("trainers-page"))
        self.assertNotContains(response, "private@secret.example")
        self.assertNotContains(response, gym.name)


class GymStaffEndpointTests(APITestCase):
    url = "/api/v1/tenants/staff/"

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")

        def user(name, gym, role, active=True, first=""):
            u = User.objects.create_user(username=name, email=f"{name}@example.com", password="x", first_name=first)
            GymMembership.objects.create(gym=gym, user=u, role=role, is_active=active)
            return u

        self.owner = user("owner", self.gym, "owner", first="Olive")
        self.desk = user("desk", self.gym, "front_desk")
        self.coach = user("coach", self.gym, "trainer")
        self.member = user("member", self.gym, "member")
        user("gone", self.gym, "manager", active=False)
        user("rivalcoach", self.rival, "trainer")

    def get(self, who):
        client = APIClient()
        client.force_authenticate(user=who)
        client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        return client.get(self.url)

    def test_lists_only_active_staff_of_this_gym(self):
        response = self.get(self.owner)
        self.assertEqual(response.status_code, 200)
        emails = {row["email"] for row in response.data}
        self.assertEqual(emails, {"owner@example.com", "desk@example.com", "coach@example.com"})
        owner_row = next(r for r in response.data if r["email"] == "owner@example.com")
        self.assertEqual(owner_row["name"], "Olive")
        self.assertEqual(owner_row["role"], "owner")
        self.assertEqual(owner_row["user_id"], self.owner.id)

    def test_front_desk_may_list(self):
        self.assertEqual(self.get(self.desk).status_code, 200)

    def test_members_and_trainers_may_not_list(self):
        self.assertEqual(self.get(self.member).status_code, 403)
        self.assertEqual(self.get(self.coach).status_code, 403)

    def test_anonymous_is_refused(self):
        response = APIClient().get(self.url, HTTP_HOST="ironclad.fitnexus.com")
        self.assertEqual(response.status_code, 401)

    def test_front_desk_cannot_add_staff(self):
        client = APIClient()
        client.force_authenticate(user=self.desk)
        client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        self.assertEqual(client.post(self.url, {}, format="json").status_code, 403)
