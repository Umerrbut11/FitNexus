"""Checklist 2027-01-02: request IDs, JSON request logs, and the Content-Security-Policy header."""

import json
import logging
import re

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.csp import GATEWAYS, policy
from apps.core.observability import JsonFormatter


PLAIN_STATIC = override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)


@PLAIN_STATIC
class RequestLogTests(TestCase):
    def test_every_answer_has_a_request_id_and_one_json_log_line(self):
        with self.assertLogs("apps.requests", level="INFO") as logs:
            response = self.client.get(reverse("web-login"))
        request_id = response["X-Request-ID"]
        self.assertRegex(request_id, r"^[0-9a-f]{32}$")
        record = logs.records[-1]
        self.assertEqual((record.method, record.status, record.route), ("GET", 200, "/login/"))
        self.assertIsInstance(record.ms, float)

    def test_a_safe_incoming_request_id_is_kept_and_an_odd_one_replaced(self):
        kept = self.client.get(reverse("web-login"), HTTP_X_REQUEST_ID="abc-123-XYZ_9")
        self.assertEqual(kept["X-Request-ID"], "abc-123-XYZ_9")
        odd = self.client.get(reverse("web-login"), HTTP_X_REQUEST_ID="<script>alert(1)</script>")
        self.assertRegex(odd["X-Request-ID"], r"^[0-9a-f]{32}$")

    def test_the_route_is_the_pattern_so_ids_and_emails_never_reach_the_log(self):
        with self.assertLogs("apps.requests", level="INFO") as logs:
            self.client.get("/api/v1/members/00000000-0000-0000-0000-000000000000/")
        self.assertNotIn("00000000-0000", logs.records[-1].route)

    def test_secrets_inside_messages_and_traces_are_redacted(self):
        try:
            raise RuntimeError("login failed password=hunter2 for postgres://u:pw123@db/x")
        except RuntimeError:
            import sys

            record = logging.makeLogRecord({"msg": "token: abc.def", "levelname": "ERROR", "exc_info": sys.exc_info()})
        line = JsonFormatter().format(record)
        for secret in ("hunter2", "pw123", "abc.def"):
            self.assertNotIn(secret, line)

    def test_json_formatter_writes_one_object_and_redacts_secrets(self):
        record = logging.makeLogRecord({"msg": "login", "levelname": "INFO", "password": "hunter2", "gym": "g1"})
        line = json.loads(JsonFormatter().format(record))
        self.assertEqual((line["msg"], line["gym"], line["password"]), ("login", "g1", "[redacted]"))


@PLAIN_STATIC
class ContentSecurityPolicyTests(TestCase):
    def test_pages_get_a_strict_policy_and_their_inline_script_carries_its_nonce(self):
        response = self.client.get(reverse("web-login"))
        header = response["Content-Security-Policy"]
        nonce = re.search(r"'nonce-([^']+)'", header).group(1)
        self.assertIn(f'nonce="{nonce}"', response.content.decode())
        self.assertNotIn("unsafe-inline", header)
        self.assertNotIn("unsafe-eval", header)
        self.assertIn("frame-ancestors 'none'", header)
        self.assertIn("object-src 'none'", header)

    def test_the_nonce_is_new_for_every_request(self):
        first = self.client.get(reverse("web-login"))["Content-Security-Policy"]
        second = self.client.get(reverse("web-login"))["Content-Security-Policy"]
        self.assertNotEqual(first, second)

    def test_forms_may_go_only_to_us_and_the_payment_gateways(self):
        form_action = next(p for p in policy("n").split("; ") if p.startswith("form-action"))
        self.assertEqual(
            form_action.split()[1:],
            ["'self'", *GATEWAYS],
        )
        self.assertIn("https://payments.jazzcash.com.pk", GATEWAYS)
        self.assertIn("https://easypay.easypaisa.com.pk", GATEWAYS)

    def test_admin_gets_the_looser_style_rule_but_still_no_outside_sites(self):
        header = self.client.get("/admin/login/")["Content-Security-Policy"]
        self.assertIn("'unsafe-inline'", header)
        self.assertIn("default-src 'self'", header)

    def test_no_template_has_an_inline_style_attribute_or_a_script_without_nonce(self):
        from pathlib import Path

        from django.conf import settings

        for path in Path(settings.BASE_DIR, "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn('style="', text, path)
            for tag in re.findall(r"<(?:script|style)(?![^>]*\bsrc=)[^>]*>", text):
                self.assertIn("csp_nonce", tag, path)
