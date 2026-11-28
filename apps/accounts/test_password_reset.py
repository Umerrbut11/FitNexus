"""Forgot password: request link, choose new password, limits, logout everywhere."""

import re

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="u", email="ayesha@example.com", password="Old-Pass-2026!",
                                             first_name="Ayesha")

    def request_reset(self, email="ayesha@example.com"):
        return self.client.post(reverse("password-reset"), {"email": email})

    def link(self):
        return re.search(r"https?://[^/]+(/password-reset/[^\s]+/)", mail.outbox[-1].body).group(1)

    def test_login_page_links_to_reset(self):
        self.assertContains(self.client.get(reverse("web-login")), reverse("password-reset"))

    def test_full_reset_flow(self):
        r = self.request_reset()
        self.assertRedirects(r, reverse("password-reset-sent"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Ayesha", mail.outbox[0].body)
        page = self.client.get(self.link(), follow=True)
        self.assertContains(page, "Choose a new password")
        r = self.client.post(page.redirect_chain[-1][0], {"new_password1": "New-Pass-2026!", "new_password2": "New-Pass-2026!"})
        self.assertRedirects(r, reverse("password-reset-complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-Pass-2026!"))

    def test_unknown_email_looks_the_same_and_sends_nothing(self):
        r = self.request_reset("nobody@example.com")
        self.assertRedirects(r, reverse("password-reset-sent"))
        self.assertEqual(len(mail.outbox), 0)

    def test_link_works_only_once(self):
        self.request_reset()
        page = self.client.get(self.link(), follow=True)
        url = page.redirect_chain[-1][0]
        self.client.post(url, {"new_password1": "New-Pass-2026!", "new_password2": "New-Pass-2026!"})
        again = self.client.get(self.link(), follow=True)
        self.assertContains(again, "This link no longer works")

    def test_weak_new_password_refused(self):
        self.request_reset()
        url = self.client.get(self.link(), follow=True).redirect_chain[-1][0]
        r = self.client.post(url, {"new_password1": "12345678", "new_password2": "12345678"})
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Old-Pass-2026!"))

    def test_reset_logs_out_other_devices(self):
        refresh = RefreshToken.for_user(self.user)
        self.request_reset()
        url = self.client.get(self.link(), follow=True).redirect_chain[-1][0]
        self.client.post(url, {"new_password1": "New-Pass-2026!", "new_password2": "New-Pass-2026!"})
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists())

    def test_requests_are_rate_limited(self):
        for _ in range(5):
            self.request_reset()
        r = self.request_reset()
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Too many reset requests")
        self.assertEqual(len(mail.outbox), 5)
