<p><img src="static/img/fitnexus-mark.svg" alt="" width="56" height="56"></p>

# FitNexus

Gym and fitness-studio management software where one installation serves many gyms. Built with Django 5.2 and
Django REST Framework.

**What it does:** gym onboarding, members and membership plans, classes and scheduling, bookings, attendance,
trainers, workout plans, notifications, reports and analytics, role-based dashboards, and payments
(cash, bank transfer, and online through **JazzCash** and **Easypaisa**).

**Roles per gym:** owner, manager, front desk, trainer, member. A user can have a different role at each gym.

![Welcome page](docs/screenshots/welcome.png)

![Owner dashboard](docs/screenshots/dashboard_owner.png)

| Dark mode | Member dashboard |
|---|---|
| ![Dark mode](docs/screenshots/dashboard_owner_dark.png) | ![Member dashboard](docs/screenshots/dashboard_member.png) |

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
- Tests: `python manage.py test` (608 tests)

On localhost there is no gym subdomain, so the login page asks for the gym's ID and the web app sends it as
`X-Tenant-ID`.

Tip: set `DJANGO_TIME_ZONE=Asia/Karachi` in `.env` so "today" on the server matches Pakistan time.

**Demo data (local only):** `python manage.py seed_demo --password "<a strong password you choose>"` creates
"Demo Gym" with an owner, manager, front desk, trainer, five members, plans, payments, classes, bookings,
check-ins and notifications, and prints the Gym ID to type on the login page. Users: `owner@demo-gym.pk`, `manager@…`,
`frontdesk@…`, `trainer@…`, `member1@…` … `member5@demo-gym.pk`. It refuses to run unless `DEBUG` is on.
Add `--history` to also create about six weeks of past check-ins and paid renewals, so the dashboard charts have a shape.

## Interface
- **Role-based dashboard.** Owner/manager: KPI cards with sparklines, an activity chart (revenue, check-ins or
  bookings), members by plan, today's classes with *On now / Next* tags, a *Needs attention* list (overdue bills,
  memberships ending soon), busiest hours and most active members, a period switch and quick actions. Trainer:
  today's classes and a fill-rate ring. Member: days-left ring, upcoming classes and latest updates.
- **Light and dark mode** (follows the device, with a switch in the top bar), success messages as toasts,
  click any table heading to sort, press `/` to jump to the search box, phone layout.
- Bootstrap, the icons, Chart.js and the fonts are served from the app itself (`static/vendor`, the same pinned
  files as the CDN), so the pages need no outside site; if a chart cannot draw, the dashboard still shows every number.

## Brand
A rubber hex dumbbell on a plate-yellow hexagon (`templates/core/_logo_mark.html`, `static/img/favicon.svg`);
"**Fit**Nexus" in Barlow Condensed. Colours from the gym floor: rubber `#15171c`, chalk `#f3f4f1`, the 15 kg
plate `#f2b705`, iron `#5b6270`; charts follow the competition plates (blue, green, red). All tokens, fonts and the
welcome page styles are in `static/css/brand.css`; `apps/core/test_brand.py` checks the colours stay readable
(WCAG AA) and that no page loads files from another site.

## Reminders and e-mails (scheduled jobs)
- `python manage.py run_daily_jobs`: marks ended memberships as expired and sends reminders (membership ending in
  7/3/1 days, class tomorrow, overdue bill). Each reminder is sent only once.
- `python manage.py send_pending_emails`: sends waiting notification e-mails (in development they are printed in
  the terminal instead of being sent).
- In production Celery Beat runs them automatically (daily at 08:00 and every 5 minutes): start
  `celery -A config worker` and `celery -A config beat`. Set `SITE_URL` in `.env` so e-mail links point to your site.

## Web app pages
| Page | URL | Who can use it |
|---|---|---|
| Dashboard | `/app/` | everyone (content depends on role) |
| Members | `/app/members/` | owner, manager, front desk add/edit; owner/manager remove (history kept) and restore |
| Trainers | `/app/trainers/` | owner, manager add a trainer (new login or existing staff); trainers see profiles |
| Classes | `/app/classes/` | staff and trainers add one-off or weekly classes and new class types; owner/manager cancel |
| Bookings | `/app/bookings/` | staff book / mark attended / no-show; trainers see who is booked into their classes; members book classes (active membership needed) and cancel their own |
| Attendance | `/app/attendance/` | staff check members in; members see their own visits |
| Memberships | `/app/memberships/` | everyone sees plans; owner/manager add and stop selling plans |
| Payments | `/app/payments/` | staff record money received (cash, bank, wallet transfer); members pay online by JazzCash / Easypaisa |
| Reports | `/app/reports/` | staff and trainers (each card only if the role may see it) |
| Workouts | `/app/workouts/` | trainers write plans (their own), owner/manager edit any, front desk view |
| Team | `/app/team/` | owner adds managers/front desk/trainers; managers add front desk/trainers |
| Settings | `/app/settings/` | owner/manager: gym details and ways to pay (only the owner changes the web address) |
| Notifications | `/app/notifications/` | everyone (own inbox and delivery preferences) |

Also: `/signup/` (a new gym creates its owner account), `/password-reset/` (forgot password, link by e-mail;
in development the e-mail is printed in the terminal).

Login keeps its tokens in HttpOnly cookies (scripts cannot read them). Each page loads its data from the API
through `FitNexus.api.fetch` in `static/js/base.js`.

## Operations (checklist, 2027-01-02)
- **Database port 5434, Redis 6380** on this computer (`docker-compose.yml`), so FitNexus, AquaMind and
  QuoteForge can run at the same time. With `runserver` on Windows use the `127.0.0.1:5434` line in `.env.example`.
- **Daily backup:** `scripts\backup_db.bat` saves `backups\fitnexus_YYYYMMDD_HHMM.dump` (keeps 14; never committed).
  ```bat
  schtasks /Create /TN "FitNexus backup" /SC DAILY /ST 21:30 /TR "\"C:\path\to\FitNexus\scripts\backup_db.bat\""
  ```
  Restore: `docker compose exec -T db pg_restore -U fitnexus -d fitnexus --clean --if-exists < backups\fitnexus_....dump`
- **Slow pages:** every request writes one JSON line with its time to `logs/fitnexus.log`;
  `python scripts\latency_report.py logs\fitnexus.log` prints p50/p95/p99 per page (`--budget-ms 800` fails when slower).
  Each answer has an `X-Request-ID` header that finds its log lines.
- **Errors:** crashes are counted on the server (never sent anywhere) and shown to the owner on Settings → Errors.
- **Feature flags** in `.env`: `FEATURE_ONLINE_PAYMENTS=false` hides the Pay buttons and refuses online checkout;
  `FEATURE_GYM_SIGNUP=false` closes the public sign-up page.

## Project layout
- `apps/` — one Django app per area (accounts, tenants, memberships, classes, bookings, attendance, trainers,
  workouts, analytics, reports, notifications, payments, dashboard, core)
- `config/settings/` — `base.py`, `dev.py`, `staging.py`, `production.py`
- `templates/`, `static/` — the server-rendered web app (`/login/` and the `/app/...` pages above)
- `docs/` — [payments](docs/PAYMENTS.md), [security review](docs/SECURITY_REVIEW_2026-11-28.md), [test report](docs/TEST_REPORT_2026-11-28.md),
  older step notes in `docs/dev-notes/`

## Security notes
Every tenant-scoped endpoint requires an active role at the resolved gym. Passwords are hashed with Argon2id
(old hashes upgrade at the next login). A Content-Security-Policy with a per-request nonce blocks injected
scripts. Payments recorded or started with an `Idempotency-Key` header are done once, even if sent twice.
Easypaisa's status check pauses for 2 minutes after 3 failures in a row (circuit breaker). Secrets come only from `.env`
(never committed). See the security review for what was checked and what is still open.
