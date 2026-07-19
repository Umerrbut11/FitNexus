# FitNexus

**Smart Fitness Business Management Platform** — a multi-tenant SaaS
for gyms, fitness studios, yoga studios, CrossFit boxes, boxing clubs,
and personal trainers.

## Status

Phase 2 (Project Skeleton) complete. No business logic or database
models exist yet — see `PROJECT_STATE` (maintained in the build
conversation) for exact phase progress.

## Architecture Summary

- **Style:** Modular monolith (Django), not microservices — see
  Phase 1 architecture notes for rationale.
- **Multi-tenancy:** Shared PostgreSQL schema, row-level `gym_id`
  scoping via `apps.core.models.TenantScopedModel` +
  `TenantScopedManager`, backed by Postgres Row-Level Security as a
  defense-in-depth layer (wired in Phase 5).
- **Apps:** `core`, `tenants`, `accounts`, `memberships`, `classes`,
  `bookings`, `attendance`, `trainers`, `workouts`, `analytics`,
  `reports`, `notifications` — each following a
  `models / services / selectors / serializers / views / tasks`
  internal structure. Business logic lives in `services.py`, never in
  views.
- **API:** Django REST Framework, versioned under `/api/v1/`, JWT
  auth (`djangorestframework-simplejwt`) for API clients, session
  auth retained for the server-rendered Bootstrap dashboard.
- **Async:** Celery + Redis for recurring class generation,
  notifications, and report generation — never run synchronously in
  the request cycle.
- **Payments:** Provider-agnostic by design. MVP supports manual
  payment tracking only (Cash, Bank Transfer, Easypaisa, JazzCash).
  Generic `Payment` / `PaymentMethod` / `Transaction` concepts are
  planned so Stripe, PayPal, or local payment APIs can be integrated
  later without a schema rewrite. Implemented in Phase 8.

## Local Development

### Prerequisites
- Docker & Docker Compose

### Setup

```bash
cp .env.example .env
# edit .env with real values (at minimum, set DJANGO_SECRET_KEY)

docker compose up --build
```

This starts:
- `web` — Django dev server on `http://localhost:8000`
- `db` — PostgreSQL 16
- `redis` — Redis 7 (Celery broker + cache)
- `celery_worker` — background task worker
- `celery_beat` — periodic task scheduler

Health check: `GET http://localhost:8000/health/`

### Running management commands

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

### Running tests

```bash
docker compose exec web pytest
```

## Project Structure

```
fitnexus/
├── config/            # Settings, root URLs, Celery app, WSGI/ASGI
│   └── settings/       # base / dev / staging / production
├── apps/               # Domain-bound Django apps (see Architecture Summary)
├── templates/          # Server-rendered Bootstrap templates
├── static/             # CSS / JS / images
├── requirements/       # base / dev / production pip requirements
├── docker/              # Dockerfile
├── docker-compose.yml
└── manage.py
```

## Contributing / Code Conventions

- Business logic → `services.py`. Read queries → `selectors.py`.
  Views stay thin (parse request → call service/selector → serialize).
- Tenant-scoped models inherit `apps.core.models.TenantScopedModel`
  and are queried via `.objects.for_tenant(gym)` — never
  `.objects.all()` on a tenant-scoped model outside a deliberate
  platform-level context.
- No placeholder code, no `TODO` comments, no "implement later" — see
  the project's build-phase governance for full rules.
