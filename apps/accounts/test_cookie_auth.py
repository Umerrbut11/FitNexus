"""Tests for the HttpOnly cookie login used by the web app (apps/accounts/cookie_auth.py)."""

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.cookie_auth import ACCESS_COOKIE, REFRESH_COOKIE, REFRESH_COOKIE_PATH
from apps.accounts.models import User

PASSWORD = "Fit-Nexus-Strong-77"

# Plain static storage so templates render without running collectstatic.
PLAIN_STATIC = override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)


@PLAIN_STATIC
@override_settings(AUTH_COOKIE_SECURE=True)
class CookieLoginTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="web", email="web@example.com", password=PASSWORD, first_name="Web")
        # A CSRF-enforcing client, like a real browser.
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.get(reverse("web-login"))  # sets the csrftoken cookie
        self.csrf = self.client.cookies["csrftoken"].value

    def login(self, password=PASSWORD, csrf=True):
        headers = {"HTTP_X_CSRFTOKEN": self.csrf} if csrf else {}
        return self.client.post(
            reverse("v1:web-auth-login"), {"email": self.user.email, "password": password}, format="json", **headers
        )

    # ----- login -----
    def test_login_page_sets_csrf_cookie(self):
        self.assertTrue(self.csrf)

    def test_login_sets_httponly_cookies_and_returns_no_tokens(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], self.user.email)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        access = response.cookies[ACCESS_COOKIE]
        refresh = response.cookies[REFRESH_COOKIE]
        self.assertTrue(access["httponly"])
        self.assertTrue(access["secure"])
        self.assertEqual(access["samesite"], "Lax")
        self.assertEqual(access["path"], "/")
        self.assertTrue(refresh["httponly"])
        self.assertTrue(refresh["secure"])
        self.assertEqual(refresh["samesite"], "Strict")
        self.assertEqual(refresh["path"], REFRESH_COOKIE_PATH)

    def test_wrong_password_is_401_and_sets_no_cookie(self):
        response = self.login(password="wrong-password")
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(ACCESS_COOKIE, response.cookies)

    def test_login_without_csrf_header_is_refused(self):
        response = self.login(csrf=False)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(ACCESS_COOKIE, response.cookies)

    @override_settings(AUTH_COOKIE_SECURE=False)
    def test_secure_flag_follows_setting_for_local_http(self):
        response = self.login()
        self.assertFalse(response.cookies[ACCESS_COOKIE]["secure"])

    # ----- using the cookie -----
    def test_session_endpoint_works_with_cookie(self):
        self.login()
        response = self.client.get(reverse("v1:web-auth-session"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], self.user.email)

    def test_session_endpoint_without_login_is_401(self):
        response = self.client.get(reverse("v1:web-auth-session"))
        self.assertEqual(response.status_code, 401)

    def test_cookie_authenticated_write_needs_csrf(self):
        """A forged cross-site POST carries the cookie but not the CSRF header."""
        self.login()
        url = reverse("v1:web-auth-session")  # GET-only view: CSRF is checked before 405
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 403)
        ok = self.client.post(url, {}, format="json", HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(ok.status_code, 405)  # authenticated, CSRF passed, method simply not allowed

    def test_tampered_cookie_is_rejected(self):
        self.login()
        self.client.cookies[ACCESS_COOKIE] = self.client.cookies[ACCESS_COOKIE].value[:-3] + "abc"
        self.assertEqual(self.client.get(reverse("v1:web-auth-session")).status_code, 401)

    def test_bearer_header_still_works_without_csrf(self):
        """Mobile / API clients are unaffected."""
        token = str(RefreshToken.for_user(self.user).access_token)
        api = APIClient(enforce_csrf_checks=True)
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(api.get(reverse("v1:web-auth-session")).status_code, 200)

    # ----- refresh -----
    def test_refresh_rotates_and_blacklists_old_token(self):
        self.login()
        old_refresh = self.client.cookies[REFRESH_COOKIE].value
        response = self.client.post(reverse("v1:web-auth-refresh"), HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("access", response.data)
        self.assertNotEqual(response.cookies[REFRESH_COOKIE].value, old_refresh)
        self.assertTrue(response.cookies[ACCESS_COOKIE].value)
        self.assertTrue(BlacklistedToken.objects.filter(token__token=old_refresh).exists())

    def test_reused_old_refresh_token_is_refused(self):
        self.login()
        old_refresh = self.client.cookies[REFRESH_COOKIE].value
        self.client.post(reverse("v1:web-auth-refresh"), HTTP_X_CSRFTOKEN=self.csrf)
        self.client.cookies[REFRESH_COOKIE] = old_refresh
        response = self.client.post(reverse("v1:web-auth-refresh"), HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(response.status_code, 401)

    def test_refresh_without_cookie_is_401(self):
        response = self.client.post(reverse("v1:web-auth-refresh"), HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(response.status_code, 401)

    def test_refresh_without_csrf_is_refused(self):
        self.login()
        self.assertEqual(self.client.post(reverse("v1:web-auth-refresh")).status_code, 403)

    # ----- logout -----
    def test_logout_blacklists_and_clears_cookies(self):
        self.login()
        refresh = self.client.cookies[REFRESH_COOKIE].value
        response = self.client.post(reverse("v1:web-auth-logout"), HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies[ACCESS_COOKIE].value, "")
        self.assertEqual(response.cookies[REFRESH_COOKIE].value, "")
        self.assertTrue(BlacklistedToken.objects.filter(token__token=refresh).exists())
        self.assertEqual(self.client.get(reverse("v1:web-auth-session")).status_code, 401)

    def test_logout_without_csrf_is_refused(self):
        """Stops another site from logging people out."""
        self.login()
        self.assertEqual(self.client.post(reverse("v1:web-auth-logout")).status_code, 403)


@PLAIN_STATIC
class AppPagesSetCsrfCookieTests(APITestCase):
    def test_pages_set_csrf_cookie_and_title(self):
        for name, title in [("app-shell", "Dashboard"), ("members-page", "Members"), ("payments-page", "Payments")]:
            client = APIClient()
            response = client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertIn("csrftoken", response.cookies, name)
            self.assertContains(response, f'<div class="topbar-page-title">{title}</div>')

    def test_pages_no_longer_store_tokens_in_browser_storage(self):
        response = APIClient().get(reverse("app-shell"))
        self.assertNotContains(response, "dashboard_tenant_fix.js")
        self.assertContains(response, "/api/v1/accounts/web/session/")
