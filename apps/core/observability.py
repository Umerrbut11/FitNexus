"""Request IDs, JSON logs and response times (checklist 2027-01-02).

RequestLogMiddleware gives every request an ID (a safe incoming X-Request-ID is kept, so a log line
can be matched across services), sends it back in the X-Request-ID header and writes one JSON line
per request: method, route (the URL pattern, not the real path, so no IDs or e-mails are logged),
status, ms and the gym. `scripts/latency_report.py` turns those lines into p50/p95/p99 per route.

JsonFormatter writes any log record as one JSON object with the current request ID. Secret-looking
fields are replaced by "[redacted]".
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_SECRET = re.compile(r"password|passwd|secret|token|authorization|cookie|api_?key|hash_?key|salt", re.I)
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
# secrets inside text too (an exception message that quotes a password, a URL with user:password@)
_SECRET_TEXT = [
    (re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*"), "[redacted]"),  # JWT
    (re.compile(r"(\w+://[^:/\s]*:)[^@\s]+@"), r"\1[redacted]@"),
    (re.compile(r"\$argon2\S+|pbkdf2_sha256\$\S+"), "[redacted]"),
    (
        re.compile(r"((?:password|passwd|secret|token|api_?key|hash_?key|salt)[\"']?\s*[=:]\s*[\"']?)[^\s\"',&}]+", re.I),
        r"\1[redacted]",
    ),
]


def redact_text(text: str) -> str:
    for pattern, replacement in _SECRET_TEXT:
        text = pattern.sub(replacement, text)
    return text
log = logging.getLogger("apps.requests")


def current_request_id() -> str | None:
    return request_id_var.get()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_text(record.getMessage()),
            "request_id": request_id_var.get(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD and not key.startswith("_"):
                line[key] = "[redacted]" if _SECRET.search(key) else value
        if record.exc_info:
            line["exc"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(line, default=str, ensure_ascii=False)


def _route(request) -> str:
    return route_pattern(request) or "unmatched"


def route_pattern(request) -> str | None:
    """The URL pattern that matched, e.g. /api/v1/members/<uuid:pk>/ (router regexes without ^ $)."""
    match = getattr(request, "resolver_match", None)
    if match is None or not match.route:
        return None
    return "/" + match.route.replace("^", "").replace("$", "")


class RequestLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        request.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        try:
            response = self.get_response(request)
            status = response.status_code
            response["X-Request-ID"] = request_id
            return response
        finally:
            tenant = getattr(request, "tenant", None)
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "route": _route(request),
                    "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                    "gym_id": str(tenant.pk) if tenant is not None else None,
                },
            )
            request_id_var.reset(token)
