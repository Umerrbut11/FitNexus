"""Built-in error tracking (checklist 2027-01-02): free, nothing leaves the server.

An unexpected crash in a page or API request (Django's got_request_exception) or a failed Celery
task (task_failure) is counted in ErrorEvent, one row per kind of error per gym. Owners see their
gym's list at GET /api/v1/errors/ and on the Settings page. The full trace stays in the log file,
found by the request ID. record_error() never raises.
"""

import hashlib
import logging
import traceback
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.core.observability import current_request_id, route_pattern

log = logging.getLogger(__name__)
APPS_DIR = Path(settings.BASE_DIR) / "apps"


def where(exc: BaseException) -> tuple[str, str]:
    """(file:function:line of the innermost frame in our code, the same without the line)."""
    ours = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).is_relative_to(APPS_DIR)]
    if not ours:
        return "outside apps", "outside apps"
    frame = ours[-1]
    name = Path(frame.filename).relative_to(APPS_DIR).as_posix()
    return f"{name}:{frame.name}:{frame.lineno}", f"{name}:{frame.name}"


def record_error(exc: BaseException, *, source: str, route: str, gym=None) -> None:
    from apps.core.models import ErrorEvent

    try:
        error_type = type(exc).__name__[:100]
        location, place = where(exc)
        fingerprint = hashlib.sha256(f"{source}|{error_type}|{place}|{route}".encode()).hexdigest()
        fields = {"location": location[:200], "last_seen": timezone.now(), "last_request_id": current_request_id() or ""}
        with transaction.atomic():
            updated = ErrorEvent.objects.filter(gym=gym, fingerprint=fingerprint).update(count=F("count") + 1, **fields)
            if not updated:
                try:
                    with transaction.atomic():
                        ErrorEvent.objects.create(
                            gym=gym, fingerprint=fingerprint, source=source, error_type=error_type,
                            route=route[:200], **fields,
                        )
                except IntegrityError:  # another process added it a moment ago
                    ErrorEvent.objects.filter(gym=gym, fingerprint=fingerprint).update(count=F("count") + 1, **fields)
    except Exception:  # noqa: BLE001 - tracking must never turn one error into two
        log.warning("could not record the error", exc_info=True)


def on_request_exception(sender, request=None, **kwargs) -> None:
    import sys

    exc = sys.exc_info()[1]
    if exc is None or request is None:
        return
    route = f"{request.method} {route_pattern(request) or 'unmatched'}"
    record_error(exc, source="web", route=route, gym=getattr(request, "tenant", None))


def on_task_failure(sender=None, exception=None, **kwargs) -> None:
    if exception is not None:
        record_error(exception, source="task", route=f"task {getattr(sender, 'name', 'unknown')}")
