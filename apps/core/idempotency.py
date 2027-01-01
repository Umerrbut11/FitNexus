"""Idempotency keys for POSTs that move money (checklist 2027-01-02).

    @idempotent
    def record(self, request): ...

With an `Idempotency-Key` header (8-100 letters, digits, - or _), the first request runs and its
answer is stored; a repeat with the same key and the same method, path and body gets that stored
answer back (header `Idempotent-Replayed: true`) and nothing is done twice. The same key with other
data is refused (422). Without the header the view runs as before.

The key row is inserted in a savepoint of the request's transaction (ATOMIC_REQUESTS): two copies
sent at the same moment wait on the unique index, the second then sees the finished first one. If
the first request fails, its transaction and its key row are rolled back together, so fixing the
form and sending again with the same key works. Keys are per gym and user and kept for 24 hours.
Permissions are checked by DRF before the view method runs, so a replay never skips them.
"""

import functools
import hashlib
import json
import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.response import Response

from apps.core.models import IdempotencyKey

HEADER = "Idempotency-Key"
KEY = re.compile(r"^[A-Za-z0-9_-]{8,100}$")
KEEP_FOR = timedelta(hours=24)


def _hash(request) -> str:
    body = json.dumps(request.data, sort_keys=True, default=str) if request.data else ""
    text = f"{request.method} {request.path}\n{body}"
    return hashlib.sha256(text.encode()).hexdigest()


def _replay(row: IdempotencyKey) -> Response:
    response = Response(row.response, status=row.status_code)
    response["Idempotent-Replayed"] = "true"
    return response


def idempotent(view_method):
    @functools.wraps(view_method)
    def wrapper(self, request, *args, **kwargs):
        key = request.headers.get(HEADER)
        if key is None:
            return view_method(self, request, *args, **kwargs)
        if not KEY.match(key):
            return Response({"detail": f"{HEADER} must be 8-100 letters, digits, - or _."}, status=422)
        gym, user, digest = request.tenant, request.user, _hash(request)
        IdempotencyKey.objects.filter(gym=gym, user=user, created_at__lt=timezone.now() - KEEP_FOR).delete()
        try:
            with transaction.atomic():
                row = IdempotencyKey.objects.create(
                    gym=gym, user=user, key=key, request_hash=digest, status_code=0, response={}
                )
        except IntegrityError:
            found = IdempotencyKey.objects.get(gym=gym, user=user, key=key)
            if found.request_hash != digest:
                return Response({"detail": f"This {HEADER} was already used for a different request."}, status=422)
            return _replay(found)
        response = view_method(self, request, *args, **kwargs)
        if response.status_code >= 400:  # nothing was done: free the key (the request rolls back anyway)
            row.delete()
            return response
        row.status_code = response.status_code
        row.response = json.loads(json.dumps(response.data, default=str))
        row.save(update_fields=["status_code", "response"])
        return response

    return wrapper
