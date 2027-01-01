from .base import *  # noqa: F401,F403
from .base import env

DEBUG = True
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=[
        "localhost",
        "127.0.0.1",
        "testserver",
        ".fitnexus.com",
    ],
)

# Browsable API is a local dev convenience only — staging/production
# stay JSON-only (smaller surface area, no HTML UI over the API).
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [  # noqa: F405
    "rest_framework.renderers.JSONRenderer",
    "rest_framework.renderers.BrowsableAPIRenderer",
]

# Wide-open CORS is acceptable in local dev only — never in staging/production.
CORS_ALLOW_ALL_ORIGINS = True

# Emails print to console instead of sending in local dev.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# django-debug-toolbar style verbosity without adding the dependency yet;
# console logging is bumped to DEBUG for local iteration.
LOGGING["loggers"]["apps"]["level"] = "DEBUG"  # noqa: F405
# runserver already prints each request: the JSON request lines go to logs/fitnexus.log only
LOGGING["loggers"]["apps.requests"]["handlers"] = ["file"]  # noqa: F405

INTERNAL_IPS = ["127.0.0.1"]
# ---------------------------------------------------------------------------
# Local development: do not require Redis
# ---------------------------------------------------------------------------

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "fitnexus-dev",
    }
}

# Execute Celery tasks locally instead of requiring a broker.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# Local http://127.0.0.1 has no HTTPS, so the auth cookies cannot be "Secure" here.
AUTH_COOKIE_SECURE = False

