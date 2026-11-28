"""Admin login brute-force limit and production API-docs lock (penetration test findings)."""

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.accounts.models import User

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC)
class AdminLoginLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser(username="root", email="root@example.com", password="Admin-Strong-2026!")

    def attempt(self, password):
        return self.client.post("/admin/login/", {"username": "root@example.com", "password": password})

    def test_locked_after_five_failures(self):
        for _ in range(5):
            self.assertEqual(self.attempt("wrong").status_code, 200)
        self.assertEqual(self.attempt("wrong").status_code, 429)
        self.assertEqual(self.attempt("Admin-Strong-2026!").status_code, 429)  # even the right password waits

    def test_success_clears_counter(self):
        for _ in range(3):
            self.attempt("wrong")
        self.assertEqual(self.attempt("Admin-Strong-2026!").status_code, 302)
        self.client.logout()
        for _ in range(5):
            self.assertEqual(self.attempt("wrong").status_code, 200)


class ProductionDocsLockedTests(TestCase):
    def test_production_settings_restrict_api_docs(self):
        import os
        import subprocess
        import sys

        env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.production", "DJANGO_SECRET_KEY": "x" * 60,
               "DATABASE_URL": "postgres://u:p@localhost:5432/db", "DJANGO_ALLOWED_HOSTS": "fitnexus.app",
               "CORS_ALLOWED_ORIGINS": "https://fitnexus.app", "EMAIL_HOST": "smtp.example.com",
               "EMAIL_HOST_USER": "x", "EMAIL_HOST_PASSWORD": "x"}
        code = ("import django;django.setup();from django.conf import settings;"
                "print(settings.SPECTACULAR_SETTINGS['SERVE_PERMISSIONS'])")
        out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout
        self.assertIn("IsAdminUser", out)
