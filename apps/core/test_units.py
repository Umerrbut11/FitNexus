"""
Unit tests: single functions / validators, no HTTP requests.
(Integration tests that go through the API live next to each app.)
"""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.core.cache import cache
from django.http import HttpResponse
from django.test import SimpleTestCase, TestCase, override_settings

from apps.accounts.cookie_auth import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    REFRESH_COOKIE_PATH,
    clear_auth_cookies,
    set_auth_cookies,
)
from apps.core.display import UserEmailField, UserNameField, display_name


class DisplayNameUnitTests(SimpleTestCase):
    def test_full_name(self):
        self.assertEqual(display_name(SimpleNamespace(first_name="Ayesha", last_name="Malik", email="a@x.com")), "Ayesha Malik")

    def test_first_name_only(self):
        self.assertEqual(display_name(SimpleNamespace(first_name="Ayesha", last_name="", email="a@x.com")), "Ayesha")

    def test_falls_back_to_email(self):
        self.assertEqual(display_name(SimpleNamespace(first_name=" ", last_name="", email="a@x.com")), "a@x.com")

    def test_none(self):
        self.assertEqual(display_name(None), "")

    def test_fields_are_read_only_and_follow_attribute(self):
        obj = SimpleNamespace(user=SimpleNamespace(first_name="Bilal", last_name="", email="b@x.com"))
        name, email = UserNameField("user"), UserEmailField("user")
        self.assertTrue(name.read_only and email.read_only)
        self.assertEqual(name.to_representation(obj), "Bilal")
        self.assertEqual(email.to_representation(obj), "b@x.com")
        self.assertEqual(email.to_representation(SimpleNamespace(user=None)), "")


@override_settings(SIMPLE_JWT={"ACCESS_TOKEN_LIFETIME": timedelta(minutes=15), "REFRESH_TOKEN_LIFETIME": timedelta(days=7)})
class CookieUnitTests(SimpleTestCase):
    @override_settings(AUTH_COOKIE_SECURE=True)
    def test_access_and_refresh_cookie_flags(self):
        r = HttpResponse()
        set_auth_cookies(r, access="A", refresh="R")
        a, f = r.cookies[ACCESS_COOKIE], r.cookies[REFRESH_COOKIE]
        self.assertEqual((a.value, a["path"], a["samesite"], a["max-age"]), ("A", "/", "Lax", 900))
        self.assertTrue(a["httponly"] and a["secure"])
        self.assertEqual((f["path"], f["samesite"], f["max-age"]), (REFRESH_COOKIE_PATH, "Strict", 604800))
        self.assertTrue(f["httponly"] and f["secure"])

    def test_refresh_optional(self):
        r = HttpResponse()
        set_auth_cookies(r, access="A")
        self.assertNotIn(REFRESH_COOKIE, r.cookies)

    @override_settings(AUTH_COOKIE_SECURE=False)
    def test_local_http_not_secure(self):
        r = HttpResponse()
        set_auth_cookies(r, access="A")
        self.assertFalse(r.cookies[ACCESS_COOKIE]["secure"])

    def test_clear_expires_both(self):
        r = HttpResponse()
        clear_auth_cookies(r)
        self.assertEqual(r.cookies[ACCESS_COOKIE]["max-age"], 0)
        self.assertEqual(r.cookies[REFRESH_COOKIE]["path"], REFRESH_COOKIE_PATH)


class SignupValidationUnitTests(TestCase):
    def serializer(self, **kw):
        from apps.accounts.signup import SignupSerializer

        data = {"first_name": "U", "email": "u@x.com", "password": "Owner-Strong-2026!", "gym_name": "G", "gym_slug": "g-1", **kw}
        return SignupSerializer(data=data)

    def test_valid(self):
        s = self.serializer()
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["gym_email"], "u@x.com")

    def test_slug_rules(self):
        for slug in ("www", "admin", "UPPER_case", "-start", "end-", "two--hyphens", "space here"):
            s = self.serializer(gym_slug=slug)
            self.assertFalse(s.is_valid(), slug)
            self.assertIn("gym_slug", s.errors, slug)

    def test_slug_is_lowercased(self):
        s = self.serializer(gym_slug="Iron-Gym")
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["gym_slug"], "iron-gym")

    def test_password_similar_to_email_refused(self):
        s = self.serializer(email="ironmanxyz@x.com", password="ironmanxyz")
        self.assertFalse(s.is_valid())


class SettingsValidationUnitTests(SimpleTestCase):
    def test_timezone(self):
        from apps.tenants.serializers import GymSettingsSerializer

        s = GymSettingsSerializer()
        self.assertEqual(s.validate_timezone("Asia/Karachi"), "Asia/Karachi")
        with self.assertRaises(Exception):
            s.validate_timezone("Mars/Olympus")

    def test_is_active_read_only(self):
        from apps.tenants.serializers import GymSettingsSerializer

        self.assertIn("is_active", GymSettingsSerializer.Meta.read_only_fields)


class PaymentMethodMetadataUnitTests(SimpleTestCase):
    def setUp(self):
        from apps.payments.serializers import PaymentMethodSerializer

        self.s = PaymentMethodSerializer()

    def test_account_only(self):
        self.assertEqual(self.s.validate_provider_metadata({"account": " 0300 "}), {"account": "0300"})
        self.assertEqual(self.s.validate_provider_metadata({}), {})

    def test_other_keys_refused(self):
        for bad in ({"password": "x"}, {"account": "1", "salt": "y"}, ["account"], {"account": 5}, {"account": "x" * 151}):
            with self.assertRaises(Exception):
                self.s.validate_provider_metadata(bad)

    def test_output_hides_other_keys(self):
        from apps.memberships.models import PaymentMethod

        pm = PaymentMethod(method_type="cash", display_name="C", provider_metadata={"account": "A", "secret": "S"})
        self.assertEqual(self.s.to_representation(pm)["provider_metadata"], {"account": "A"})


class RecordPaymentValidationUnitTests(SimpleTestCase):
    def test_amount_and_method(self):
        from apps.payments.serializers import RecordPaymentSerializer

        fields = RecordPaymentSerializer().fields
        self.assertEqual(fields["amount"].min_value, Decimal("0.01"))
        self.assertEqual(set(dict(RecordPaymentSerializer.METHOD_CHOICES)), {"cash", "bank_transfer", "jazzcash", "easypaisa"})


class StaffRulesUnitTests(SimpleTestCase):
    def test_who_manages_whom(self):
        from apps.tenants.staff import MANAGEABLE_BY

        self.assertEqual(MANAGEABLE_BY["owner"], {"manager", "front_desk", "trainer"})
        self.assertEqual(MANAGEABLE_BY["manager"], {"front_desk", "trainer"})
        self.assertNotIn("front_desk", MANAGEABLE_BY)
        self.assertNotIn("owner", set().union(*MANAGEABLE_BY.values()))  # nobody can create or manage an owner here


class ResetRateLimitUnitTests(SimpleTestCase):
    def test_five_then_blocked(self):
        from apps.accounts.password_reset import RESET_LIMIT_PER_HOUR, _over_limit

        cache.delete("unit-key")
        results = [_over_limit("unit-key") for _ in range(RESET_LIMIT_PER_HOUR + 1)]
        self.assertEqual(results, [False] * RESET_LIMIT_PER_HOUR + [True])


class ReservedSlugUnitTests(SimpleTestCase):
    def test_site_words_reserved(self):
        from apps.accounts.signup import RESERVED_SLUGS

        self.assertTrue({"www", "api", "admin", "app", "static"} <= RESERVED_SLUGS)
