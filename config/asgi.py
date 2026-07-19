"""
ASGI entry point.

Currently serves the same Django application as WSGI — Django
Channels is deliberately deferred (see Phase 1 architecture notes:
polling-based updates ship first; WebSockets are only introduced with
evidence of need, e.g. live booking-availability updates). This file
exists now so that switching to Channels later is a config change,
not a restructure.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

application = get_asgi_application()
