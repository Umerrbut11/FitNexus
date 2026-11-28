# FitNexus

Gym and fitness-studio management software where one installation serves many gyms. Built with Django 5.2 and
Django REST Framework.

**What it does:** gym onboarding, members and membership plans, classes and scheduling, bookings, attendance,
trainers, workout plans, notifications, reports and analytics, role-based dashboards, and payments
(cash, bank transfer, and online through **JazzCash** and **Easypaisa**).

**Roles per gym:** owner, manager, front desk, trainer, member. A user can have a different role at each gym.

## Stack
Django 5.2 · DRF 3.18 · SimpleJWT · PostgreSQL · Celery + Redis · drf-spectacular (OpenAPI) · Bootstrap web UI.

## Run it locally (Windows)
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements\dev.txt
copy .env.example .env        &rem then edit .env
python manage.py migrate
python manage.py runserver
```
- API docs: http://127.0.0.1:8000/api/v1/docs/
- Web app: http://127.0.0.1:8000/login/
- Tests: `python manage.py test` (404 tests)

On localhost there is no gym subdomain, so the login page asks for the gym's ID and the web app sends it as
`X-Tenant-ID`.

## Project layout
- `apps/` — one Django app per area (accounts, tenants, memberships, classes, bookings, attendance, trainers,
  workouts, analytics, reports, notifications, payments, dashboard, core)
- `config/settings/` — `base.py`, `dev.py`, `staging.py`, `production.py`
- `templates/`, `static/` — the server-rendered web app (`/login/`, `/app/`, `/app/members/`)
- `docs/` — [payments](docs/PAYMENTS.md), [security review](docs/SECURITY_REVIEW_2026-11-28.md),
  older step notes in `docs/dev-notes/`

## Security notes
Every tenant-scoped endpoint requires an active role at the resolved gym. Secrets come only from `.env`
(never committed). See the security review for what was checked and what is still open.
