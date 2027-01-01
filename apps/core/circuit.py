"""Circuit breaker for calls to outside services (checklist 2027-01-02).

After `threshold` failures in a row the breaker opens: for `reset_seconds` the call is not even tried
and the caller gets an immediate error instead of waiting for a timeout each time (Easypaisa's
status check waits up to 15 s). After the pause the next call goes through; success closes the
breaker, failure opens it again. State lives in the Django cache (Redis in production), so every
web and Celery process sees the same breaker.
"""

import time

from django.core.cache import cache


class CircuitOpenError(RuntimeError):
    def __init__(self, name: str, retry_in: int):
        super().__init__(f"{name} is paused after repeated failures; tried again in {retry_in} s")
        self.retry_in = retry_in


class CircuitBreaker:
    def __init__(self, name: str, threshold: int = 3, reset_seconds: int = 120):
        if threshold < 1 or reset_seconds < 1:
            raise ValueError("threshold and reset_seconds must be at least 1")
        self.name, self.threshold, self.reset_seconds = name, threshold, reset_seconds
        self._failures = f"circuit:{name}:failures"
        self._open_until = f"circuit:{name}:open_until"

    def check(self) -> None:
        """Raise CircuitOpenError while the breaker is open."""
        until = cache.get(self._open_until)
        if until is not None and until > time.time():
            raise CircuitOpenError(self.name, max(1, round(until - time.time())))

    def success(self) -> None:
        cache.delete_many([self._failures, self._open_until])

    def failure(self) -> None:
        cache.add(self._failures, 0, timeout=self.reset_seconds * 10)
        try:
            failures = cache.incr(self._failures)
        except ValueError:  # expired between add and incr
            cache.set(self._failures, 1, timeout=self.reset_seconds * 10)
            failures = 1
        if failures >= self.threshold:
            cache.set(self._open_until, time.time() + self.reset_seconds, timeout=self.reset_seconds)

    def state(self) -> str:
        try:
            self.check()
        except CircuitOpenError:
            return "open"
        return "closed"


easypaisa_inquiry = CircuitBreaker("easypaisa-inquiry")
