# Security review — 2026-11-28

Scope: the whole Django API (14 apps), settings, dependencies, the new JazzCash / Easypaisa checkout.
Method: read the code, attacked the API with tests (a user from another gym, staff of one gym against
accounts used elsewhere, tampered gateway callbacks), `manage.py check --deploy`, bandit, pip-audit.
Every fixed problem has a regression test that failed before the fix.

## Fixed

| # | Severity | Problem | Fix | Test |
|---|---|---|---|---|
| S-1 | **Critical** | Any logged-in user could **update or delete any gym** (`PATCH/PUT/DELETE /api/v1/tenants/gyms/<id>/`), and list all gyms. | Gym list/detail show only the user's own gyms; update only through `/tenants/me/` (owner/manager); no delete through the API. | `apps/core/test_security_regressions.py::GymEndpointTests` |
| S-2 | **High** | `IsTenantScoped` only checked that a gym was resolved, not that the user **belongs** to it. A user of gym B could read gym A's membership plans and payment methods via A's subdomain or `X-Tenant-ID`; suspended staff kept access. | `IsTenantScoped` now requires an **active** `GymMembership` at the resolved gym for logged-in users. | `CrossTenantTests` |
| S-3 | **High** | **Account takeover**: staff "adding a member" with an existing e-mail set that account's password and name — e.g. the owner of another gym. Staff could also change e-mail/password of members who use their account at other gyms. | Existing accounts are linked without touching password/name (a password is refused); log-in details of an account used at another gym can't be changed by this gym's staff. | `MemberAccountTakeoverTests` |
| S-4 | Medium | Sign-up and member creation ignored `AUTH_PASSWORD_VALIDATORS` ("password123" was accepted). | `validate_password` on both. | `apps/accounts/tests.py::test_weak_password_is_refused` |
| S-5 | Medium | Known vulnerabilities in Django 5.2.16 and DRF 3.16.1 (pip-audit). | Django 5.2.19, DRF 3.18.2; `pip-audit -r requirements/production.txt`: no known vulnerabilities. | full suite (404 tests) |
| S-6 | Low | A test trainer password and a local gym UUID were written in note files in the project root. | Notes moved to `docs/dev-notes/` with the values removed. | — |
| S-7 | — | Payments code was broken since 2026-11-04 (services.py overwritten, Stripe settings commented out): nothing started. | Restored from the last commit; Stripe removed. | full suite |

## New payment code (JazzCash / Easypaisa) — designed against these attacks
Tampered or unsigned callback, smaller amount, replayed callback, another gym's method, another member's
payment, fake Easypaisa "status=0000" redirect, cross-gym verify. See `docs/PAYMENTS.md`; 29 tests.

## Checked, no change needed
- Production settings: HTTPS redirect, HSTS, secure cookies, `X_FRAME_OPTIONS=DENY`, no wide-open CORS;
  `check --deploy` reports no security warnings.
- Login, refresh, logout and sign-up are rate-limited (`auth`, 10/min). JWT refresh tokens rotate and are blacklisted.
- `static/js/members.js` escapes all data it puts into HTML.
- bandit (medium+): no open findings.

## Fixed in the follow-up (same day)
- **JWT moved out of `sessionStorage` into HttpOnly cookies.** The web app logs in through
  `/api/v1/accounts/web/{login,refresh,logout,session}/` (`apps/accounts/web_auth_views.py`). Tokens are set as
  `fn_access` (HttpOnly, Secure, SameSite=Lax, path `/`) and `fn_refresh` (HttpOnly, Secure, SameSite=Strict, only
  sent to `/api/v1/accounts/web/`). No token appears in any response body or in page JavaScript.
  Every cookie-authenticated request, including login, refresh and logout, must pass Django's CSRF check
  (`X-CSRFToken`). `Authorization: Bearer` clients (mobile/API) are unchanged and need no CSRF token.
  Refresh rotates the token and blacklists the old one; logout blacklists it and clears the cookies.
  Tests: `apps/accounts/test_cookie_auth.py` (18). On local `http://` set `AUTH_COOKIE_SECURE=False` (dev settings do).
- One shared API client (`FitNexus.api.fetch` in `static/js/base.js`) replaces four copies; the global `fetch`
  patch `dashboard_tenant_fix.js` is removed.
- Dashboard role: already read from `/api/v1/tenants/me/` (no probing); nothing to change.
- Three unused imports removed; `ruff check apps config` is clean.

- **Foreign user ids (found while building the new pages).** `ClassSchedule/ClassSession.instructor`,
  `CheckIn.user`, `CheckIn.checked_in_by` and `Membership.user` accepted ANY user id in the system. Staff of one
  gym could attach a user from another gym, and the new name fields would then have shown that person's name
  and email. Now: instructor = this gym's active owner/manager/trainer; check-in user and membership user = this
  gym's active members; checked_in_by = this gym's active owner/manager/front desk. Tests:
  `ForeignUserIdTests` in `apps/core/test_security_regressions.py` (7).
- New read-only endpoint `GET /api/v1/tenants/staff/` (owner, manager, front desk only; this gym only) for the
  page pickers. Tests: `apps/core/test_web_pages.py`.

- Member self-booking: `GET /api/v1/classes/upcoming/` (any active role, own gym only) lists only scheduled,
  not-yet-started sessions for up to 30 days with spots left and the caller's OWN booking; no notes, user ids or
  other people's bookings. Tests: `apps/classes/test_upcoming.py` (7).
- Analytics charts now label people by full name (or email) instead of login username.
  Tests: `apps/analytics/test_display_names.py`.

- Booking rule: a person whose role is "member" can only be booked (by themselves or by staff) when they hold an
  ACTIVE membership covering the class date; the booking records that membership. Staff/trainers booking
  themselves are not affected. Tests: `BookingNeedsActiveMembershipTests` in `apps/bookings/tests.py` (6).

- Found while adding the missing features (all with regression tests):
  - Any manager could switch the whole gym off (`is_active`) or change its web address through `/tenants/me/`;
    `is_active` is no longer writable there and only the owner changes the address; time zone validated.
  - Payment-method `provider_metadata` (readable by every member) may now only hold `{account: text}`.
  - Cancelling a class left its bookings confirmed and nobody was told; bookings are now cancelled and members
    notified.
- New features follow the same rules: staff / trainer / gym sign-up never set the password of an existing
  account; password reset gives the same answer for unknown e-mails, is rate-limited (5/hour per IP and per
  e-mail) and logs out other devices; team rules stop anyone changing an owner or their own access.

## Still open (decide / do later)
- Dev-only tools with advisories: pytest 8.3.4, black 24.10.0 (not deployed; upgrade when convenient).
- Add a Content-Security-Policy header before going public (Bootstrap is loaded from a CDN, so the policy must allow it).

