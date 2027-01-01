"""
Base settings shared by every environment.

Environment-specific settings (dev.py, staging.py, production.py)
import * from this module and override/extend only what genuinely
differs. Nothing environment-specific (DEBUG, ALLOWED_HOSTS behavior,
email backend, etc.) should be hardcoded here.
"""

from datetime import timedelta

from celery.schedules import crontab
from pathlib import Path

import environ

# ---------------------------------------------------------------------------
# Paths & environment
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    environ.Env.read_env(str(ENV_FILE))

SECRET_KEY = env("DJANGO_SECRET_KEY")

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "corsheaders",
    "django_celery_beat",
]

LOCAL_APPS = [
    "apps.core",
    "apps.tenants",
    "apps.accounts",
    "apps.memberships",
    "apps.classes",
    "apps.bookings",
    "apps.attendance",
    "apps.trainers",
    "apps.workouts",
    "apps.analytics",
    "apps.reports",
    "apps.notifications",
    "apps.payments",
    "apps.dashboard",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

MIDDLEWARE = [
    # Checklist 2027-01-02: request ID + one JSON log line per request (first, so it times
    # everything), and the Content-Security-Policy header.
    "apps.core.observability.RequestLogMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "apps.core.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Tenant resolution must run after AuthenticationMiddleware so
    # request.user is available for membership-based tenant checks.
    "apps.core.middleware.TenantMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.features.features_context",
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

DATABASES = {
    "default": env.db("DATABASE_URL")
}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)

# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

# AUTH_USER_MODEL points at the custom user model built in Phase 4.
# Declared now so no migration ever runs against django.contrib.auth's
# default User — switching this after the first migration is a
# painful, sometimes destructive, data migration.
AUTH_USER_MODEL = "accounts.User"

# Checklist 2027-01-02: Argon2id (memory-hard, the OWASP first choice) for every new or changed
# password. The other hashers stay listed so existing PBKDF2 hashes still log in; Django re-hashes
# them with Argon2id at the next successful login, so nobody has to reset a password.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = env("DJANGO_TIME_ZONE", default="UTC")
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static & media
# ---------------------------------------------------------------------------

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Modern (Django 4.2+) storage config, replacing the deprecated
# STATICFILES_STORAGE / DEFAULT_FILE_STORAGE settings. Environments
# that need a different backend (e.g. production swapping in
# WhiteNoise's compressed+manifested storage) override the
# "staticfiles" key only — see settings/production.py.
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        # Bearer header (mobile / API) or the web app's HttpOnly cookie (+ CSRF).
        "apps.accounts.cookie_auth.CookieJWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "auth": "10/min",
        "checkout": "20/min",
        "gateway_callback": "60/min",
    },
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "FitNexus API",
    "DESCRIPTION": "Smart Fitness Business Management Platform — API for gyms, "
    "studios, trainers, and their members.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Every tenant-scoped endpoint requires this header for non-subdomain
    # clients (mobile apps) — documented globally so it shows on every
    # relevant operation without repeating it per-view.
    "SCHEMA_PATH_PREFIX": "/api/v1/",
}

# Sender of password-reset and notification e-mails (production overrides it).
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="FitNexus <no-reply@fitnexus.app>")
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24  # reset links expire after 1 day

# HttpOnly auth cookies are HTTPS-only unless DEBUG (local development).
AUTH_COOKIE_SECURE = env.bool("AUTH_COOKIE_SECURE", default=True)

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = True

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------

CELERY_BROKER_URL = env("REDIS_URL", default="redis://redis:6379/0")
CELERY_RESULT_BACKEND = env("REDIS_URL", default="redis://redis:6379/0")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# Scheduled jobs (apps/notifications/tasks.py). Times use CELERY_TIMEZONE.
CELERY_TIMEZONE = env("DJANGO_TIME_ZONE", default="UTC")
CELERY_BEAT_SCHEDULE = {
    "daily-reminders": {"task": "notifications.run_daily_jobs", "schedule": crontab(hour=8, minute=0)},
    "send-emails": {"task": "notifications.send_pending_emails", "schedule": crontab(minute="*/5")},
}

# Django admin: path (move it in production, e.g. ADMIN_URL=staff-7f3k/) and login limits.
ADMIN_URL = env("ADMIN_URL", default="admin/")
ADMIN_LOGIN_MAX_FAILURES = 5
ADMIN_LOGIN_WINDOW = 15 * 60

# Public address of the site, used in links inside e-mails.
SITE_URL = env("SITE_URL", default="http://127.0.0.1:8000")

# ---------------------------------------------------------------------------
# Cache (Redis)
# ---------------------------------------------------------------------------

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://redis:6379/1"),
    }
}

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        # one JSON object per line with the request ID (apps/core/observability.py)
        "json": {"()": "apps.core.observability.JsonFormatter"},
        "verbose": {
            "format": "[{asctime}] {levelname} {name} {module}.{funcName}:{lineno} — {message}",
            "style": "{",
        },
        "simple": {
            "format": "{levelname} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": env("DJANGO_LOG_FORMAT", default="json"),
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": BASE_DIR / "logs" / "fitnexus.log",
            "maxBytes": 1024 * 1024 * 10,  # 10 MB
            "backupCount": 5,
            "formatter": "json",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django": {
            "handlers": ["console", "file"],
            "level": env("DJANGO_LOG_LEVEL", default="INFO"),
            "propagate": False,
        },
        "apps": {
            "handlers": ["console", "file"],
            "level": "DEBUG",
            "propagate": False,
        },
        "celery": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
        # one JSON line per request (apps/core/observability.py), read by scripts/latency_report.py
        "apps.requests": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
# ---------------------------------------------------------------------------
# Feature flags (apps/core/features.py, checklist 2027-01-02)
# ---------------------------------------------------------------------------
FEATURE_ONLINE_PAYMENTS = env.bool("FEATURE_ONLINE_PAYMENTS", default=True)
FEATURE_GYM_SIGNUP = env.bool("FEATURE_GYM_SIGNUP", default=True)

# ---------------------------------------------------------------------------
# Payment gateways (JazzCash, Easypaisa) — credentials only from the environment
# ---------------------------------------------------------------------------
# Leave a gateway's variables empty to switch it off: starting a checkout then
# answers 503 and staff can still record payments by hand.

PAYMENT_GATEWAYS = {
    "jazzcash": {
        "environment": env("JAZZCASH_ENVIRONMENT", default="sandbox"),  # sandbox | production
        "merchant_id": env("JAZZCASH_MERCHANT_ID", default=""),
        "password": env("JAZZCASH_PASSWORD", default=""),
        "integrity_salt": env("JAZZCASH_INTEGRITY_SALT", default=""),
        "txn_type": env("JAZZCASH_TXN_TYPE", default=""),  # "" = customer chooses
        "expiry_hours": env.int("JAZZCASH_EXPIRY_HOURS", default=24),
    },
    "easypaisa": {
        "environment": env("EASYPAISA_ENVIRONMENT", default="sandbox"),  # sandbox | production
        "store_id": env("EASYPAISA_STORE_ID", default=""),
        "hash_key": env("EASYPAISA_HASH_KEY", default=""),
        "payment_method": env("EASYPAISA_PAYMENT_METHOD", default=""),  # "" = customer chooses
        "expiry_hours": env.int("EASYPAISA_EXPIRY_HOURS", default=24),
        # Server-to-server status inquiry: without it, Easypaisa payments wait
        # for staff to confirm them from the merchant portal.
        "api_username": env("EASYPAISA_API_USERNAME", default=""),
        "api_password": env("EASYPAISA_API_PASSWORD", default=""),
        "account_number": env("EASYPAISA_ACCOUNT_NUMBER", default=""),
        "inquiry_url": env("EASYPAISA_INQUIRY_URL", default=""),
    },
}

# Public base URL the gateways send customers back to, e.g. https://app.fitnexus.com
# (set it in production so callback URLs never depend on the request's Host header).
PAYMENT_CALLBACK_BASE_URL = env("PAYMENT_CALLBACK_BASE_URL", default="")
