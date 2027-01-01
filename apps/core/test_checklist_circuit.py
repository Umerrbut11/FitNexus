"""Checklist 2027-01-02: the circuit breaker, and Easypaisa's status check behind it."""

import time
import urllib.error
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.core.circuit import CircuitBreaker, CircuitOpenError, easypaisa_inquiry
from apps.payments.gateways.base import GatewayError
from apps.payments.gateways.easypaisa import EasypaisaGateway

CONFIG = {
    "environment": "sandbox", "store_id": "12345", "hash_key": "ABCDEFGHIJKLMNOP", "payment_method": "",
    "expiry_hours": 24, "api_username": "apiuser", "api_password": "apipass", "account_number": "",
    "inquiry_url": "",
}
LOCAL_CACHE = override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})


@LOCAL_CACHE
class CircuitBreakerTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_opens_after_the_threshold_and_says_when_it_tries_again(self):
        breaker = CircuitBreaker("t", threshold=3, reset_seconds=60)
        for _ in range(2):
            breaker.failure()
        breaker.check()  # 2 of 3: still closed
        breaker.failure()
        with self.assertRaises(CircuitOpenError) as opened:
            breaker.check()
        self.assertGreater(opened.exception.retry_in, 50)
        self.assertEqual(breaker.state(), "open")

    def test_a_success_resets_the_count(self):
        breaker = CircuitBreaker("t", threshold=2, reset_seconds=60)
        breaker.failure()
        breaker.success()
        breaker.failure()
        breaker.check()  # only one failure since the success

    def test_after_the_pause_a_call_goes_through_again(self):
        breaker = CircuitBreaker("t", threshold=1, reset_seconds=60)
        breaker.failure()
        with mock.patch("apps.core.circuit.time.time", return_value=time.time() + 61):
            breaker.check()

    def test_bad_settings_are_refused(self):
        with self.assertRaises(ValueError):
            CircuitBreaker("t", threshold=0)


@LOCAL_CACHE
class EasypaisaInquiryBreakerTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @override_settings(PAYMENT_GATEWAYS={"easypaisa": CONFIG})
    def test_three_failed_inquiries_pause_the_next_one_without_a_network_call(self):
        gateway = EasypaisaGateway(CONFIG)
        down = urllib.error.URLError("no route")
        with mock.patch("urllib.request.urlopen", side_effect=down) as call:
            for _ in range(3):
                with self.assertRaises(GatewayError):
                    gateway.inquire("T1")
            self.assertEqual(call.call_count, 3)
            with self.assertRaisesRegex(GatewayError, "paused"):
                gateway.inquire("T1")
            self.assertEqual(call.call_count, 3)  # not tried while paused
        self.assertEqual(easypaisa_inquiry.state(), "open")
