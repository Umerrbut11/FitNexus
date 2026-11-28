# FitNexus test report: 28 November 2026

Covers the four kinds of testing requested: **penetration testing, unit testing, integration testing and user
acceptance testing**. Every number below comes from a run that can be repeated with the commands at the end.

## Summary

| Kind of testing | What was run | Result |
|---|---|---|
| Penetration test (API) | 64 real HTTP attacks against a running server, two gyms, every role | **64/64 blocked** |
| Penetration test (browser) | Stored XSS payloads in 8 kinds of data, every page as owner and member | **0 scripts ran** |
| Configuration | `check --deploy` (production settings), response headers, exposed endpoints | **0 security warnings** after fixes |
| Unit + integration tests (Python) | Django test suite | **555 passed, 0 failed** |
| Unit tests (JavaScript) | 18 tests of the shared page helpers in a real browser | **18/18 passed** |
| Code coverage | Lines of application code run by the tests | **93%** |
| User acceptance tests | 20 real-world stories in a browser, from an empty database | **20/20 passed**, 0 JavaScript errors |

## Problems found by this testing (all fixed, with regression tests)

| # | Found by | Problem | Severity | Fix |
|---|---|---|---|---|
| 1 | Penetration test (config) | API documentation and schema (`/api/v1/docs/`, `/api/v1/schema/`) open to anyone: they list every endpoint | Low | Production settings allow them only for Django admin users |
| 2 | Penetration test (G3) | Django admin login had no limit on password guesses | Medium | 5 failures per 15 minutes per IP, then HTTP 429; admin path can be moved with `ADMIN_URL` |
| 3 | User acceptance (UAT-05) | If Bootstrap's script didn't load (CDN blocked / offline), 'Add member' and 'Edit member' did nothing | Medium | Shared modal helper with a fallback (`FitNexus.util.showModal`), also used on Payments |
| 4 | Coverage review | `seed_demo` and the Celery task wrappers had no tests | Low | 4 tests added |

No attack in the penetration test succeeded. Earlier the same day (feature work) these were also found and fixed:
managers could switch the whole gym off or change its web address; payment-method data readable by members could hold
secrets; cancelling a class left bookings confirmed; several fields accepted user ids from other gyms (see
`docs/SECURITY_REVIEW_2026-11-28.md`).

## 1. Penetration test

**How:** `security/pentest.py` sends real requests to a running server. The database has the demo gym (owner, manager,
front desk, two trainers, members) and a second "attacker" gym with its own owner and member. Each check is an attack;
PASS means it was blocked. A second browser test planted script code in names and checked whether it ran.

**Authentication**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| A1 | JWT with alg=none (forged, no signature) | PASS | 401 |
| A2 | JWT payload changed to another user id (old signature) | PASS | 401 |
| A3 | JWT signed with a guessed secret key | PASS | 401 |
| A4 | API call with no login | PASS | 401 |
| A5 | Re-use an old refresh token after it was rotated (stolen token replay) | PASS | 200/401 |
| A6 | Use refresh token after logout | PASS | logout 200, reuse 401 |

**CSRF**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| A7 | Cookie login without CSRF header (login CSRF / cross-site form) | PASS | 403 |
| A9 | Cookie-authenticated write without CSRF header (forged request from another site) | PASS | 403 |
| A10 | Forced logout from another site (no CSRF header) | PASS | 403 |

**Session cookies**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| A8 | Login tokens readable by JavaScript? (cookies must be HttpOnly, not in body) | PASS | 200 httponly x2 |

**Account enumeration**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| A11 | Password reset tells whether an e-mail has an account | PASS | 302->/password-reset/sent/ vs 302 |

**Account takeover**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| A12 | Sign up with an existing owner's e-mail and a new password | PASS | 400 |
| B5 | Gym B adds gym A's owner as staff with no password (link only, never takeover) | PASS | 201, A owner still ok 200 |

**Privilege escalation**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| A13 | Register with role=OWNER / is_staff / is_superuser in the request | PASS | 201 {"id":13,"email":"x29b93@x.com","first_name":"a","last_name":"b","role":"MEMBER" |
| C1 | Member creates a free membership plan | PASS | 403 |
| C2 | Member adds themselves as a manager | PASS | 403 |
| C3 | Member records a payment (fake money) | PASS | 403 |
| C4 | Member removes another member | PASS | 403 |
| C5 | Member renames the gym | PASS | 403 |
| C6 | Member lists all members | PASS | 403 |
| C7 | Member reads revenue | PASS | 403 |
| C8 | Member adds a payment method | PASS | 403 |
| C9 | Trainer creates a membership plan | PASS | 403 |
| C10 | Front desk removes the owner | PASS | 403 |
| C11 | Manager removes the owner | PASS | 403 |
| C12 | Manager promotes someone to manager | PASS | 400 |
| C13 | Front desk edits gym settings | PASS | 403 |
| C14 | Manager changes the gym's web address | PASS | 403 |
| C16 | Member creates a class type | PASS | 403 |
| C17 | Member calls staff management | PASS | 403 |
| C21 | Member books a class for another member | PASS | 400 |
| C22 | Trainer edits another trainer's workout plan | PASS | 403 |
| C23 | Trainer creates a plan in another trainer's name | PASS | 403 |
| C25 | Trainer cancels a member's booking in their class | PASS | 403 |

**Tenant isolation**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| B1 | Owner of gym B reads gym A's data with X-Tenant-ID of gym A (17 endpoints) | PASS | all 403 |
| B4 | Gym B creates a membership using gym A's plan and a gym A user id | PASS | 400 |

**Tenant isolation (IDOR)**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| B2 | Owner of gym B opens gym A records by ID from inside gym B | PASS | all 404 |
| B3 | Owner of gym B deletes gym A records by ID | PASS | blocked |

**Data exposure**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| C15 | Trainer reads other people's payments (may only see their own bills) | PASS | 0 rows, all their own |
| C20 | Member's payment list contains only their own bills | PASS | 1 rows |
| C24 | Trainer sees only bookings for their own classes | PASS | 16 rows |
| D4 | Store a secret in payment-method data that members can read | PASS | 400 |

**IDOR**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| C18 | Member opens another member's booking by ID | PASS | 404 |
| C19 | Member cancels another member's booking | PASS | 404 |

**Mass assignment**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| D1 | Member marks own booking 'attended' | PASS | 403 |
| D2 | Switch the whole gym off via settings (is_active=false) | PASS | is_active=True |
| D3 | Create a bill already marked 'paid' | PASS | pending |
| D5 | Make a plain member the instructor of a class | PASS | 400 |

**Tampering**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| D6 | Record a check-in as 'processed by' a member | PASS | 400 |
| D7 | Record a negative payment | PASS | 400 |

**SQL injection**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| E1 | SQL injection in member search | PASS | 200 count=0 |
| E2 | DROP TABLE through search box | PASS | members still there: 5 |

**Input validation**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| E3 | Garbage in a number parameter | PASS | 400 |
| E4 | Broken JSON body | PASS | 400 |
| E5 | 10,000-character name | PASS | 400 |
| E6 | Invalid ID in URL | PASS | 404 |
| E8 | Malformed X-Tenant-ID header | PASS | 400 |

**Stored XSS (setup)**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| E7 | Save a script as a class name (API stores text; pages must escape it - see browser test) | PASS | 201 |

**Payment tampering**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| F1 | Fake JazzCash 'paid' callback with a forged hash | PASS | 200 |
| F2 | Fake Easypaisa 'paid' callback | PASS | 200 |
| F3 | Member marks an online payment as paid by hand | PASS | 403 |

**Brute force**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| G1 | 12 wrong passwords in a row (login rate limit) | PASS | [401, 429, 429, 429, 429, 429, 429, 429, 429, 429, 429, 429] |
| G3 | 7 wrong passwords on the Django admin login | PASS | [200, 200, 200, 200, 200, 429, 429] |

**Abuse**

| ID | Attack | Result | Server answer |
|---|---|---|---|
| G2 | Rapid sign-up attempts | PASS | [429] |

**Stored cross-site scripting (browser)**: payloads such as `<img src=x onerror=...>` and `"><svg onload=...>` were
saved as a member's name, class type, plan, trainer bio, exercise, workout plan, payment-method account and gym city,
then every page was opened as owner and as member. Result: the text is shown as plain text wherever that data
appears; **no script ran and no browser dialog opened**.

**Configuration**
- Response headers: `X-Frame-Options: DENY` (no clickjacking), `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`.
- `python manage.py check --deploy` with production settings: **no security warnings** (HTTPS redirect, HSTS 1 year, secure cookies, DEBUG off). The remaining messages are only API-documentation generator notes.
- Login tokens are in HttpOnly cookies (`fn_access` SameSite=Lax, `fn_refresh` SameSite=Strict, only sent to the refresh/logout URLs); never in page JavaScript.
- Dependencies: `pip-audit` found no known vulnerabilities; `bandit` (medium+) found no issues.

## 2. Unit tests

Test single functions and rules without going through the API.

- **Python** (`apps/core/test_units.py` and unit tests inside apps): name formatting, login-cookie flags (HttpOnly,
  Secure, SameSite, lifetimes), sign-up validation (reserved / invalid web addresses, weak passwords), time-zone
  validation, payment-method data rules, record-payment limits, who-manages-whom rules, reset rate limiter,
  payment hashing (JazzCash HMAC-SHA256, Easypaisa AES), reminder jobs, report generation.
- **JavaScript** (`tests/js/base_util.test.js`, run in Chromium): HTML escaping, money/date/time formatting, local
  dates (no UTC shift), form reading, table and select filling (escaped), error-message wording, CSRF cookie reading,
  two-click confirm. **18/18 passed.**

## 3. Integration tests

Go through the real API and database together (Django test client), including permissions for every role and
cross-gym checks. Highlights:

- `apps/core/test_integration_flow.py`: **one full gym day** using only HTTP calls: sign up a gym, add a plan, front
  desk and trainer, register a member, trainer schedules a class, member books it, trainer sees the booking, front desk
  checks her in and takes cash, owner's dashboard shows 1 member / PKR 5,000 / 100% attendance, a revenue report is
  generated, the class is cancelled (booking cancelled, member notified), logout ends the session.
- Security regression tests for every fix from the security review and this test.

| App | Unit tests | Integration tests |
|---|---|---|
| accounts | 1 | 38 |
| analytics | 0 | 46 |
| attendance | 0 | 14 |
| bookings | 0 | 31 |
| classes | 0 | 44 |
| core | 30 | 35 |
| dashboard | 6 | 23 |
| memberships | 0 | 27 |
| notifications | 13 | 32 |
| payments | 28 | 49 |
| reports | 0 | 27 |
| tenants | 2 | 32 |
| trainers | 0 | 39 |
| workouts | 0 | 38 |
| **Total** | **80** | **475** |

(Classified automatically: a test that makes an HTTP request through the API is counted as integration.)

**Coverage:** 93% of application code lines are run by the tests. Lowest: the Easypaisa adapter (80%), member management views (79%), and two unused developer files.

## 4. User acceptance tests

`tests/uat/uat.js` acts out real-world stories in Chromium against a server with an **empty database** (a brand-new
gym), mostly by clicking through the pages like a real user. Bootstrap's script was deliberately blocked to prove
the pages work without it.

| ID | Who | Story | Acceptance condition | Result | What happened |
|---|---|---|---|---|---|
| UAT-01 | New owner | Sign up a new gym from the login page | Account + gym created, owner lands on the dashboard and sees the Gym ID and next steps | PASS | Gym ID 46e85cc0-3e76-4e4b-911f-c921dbc8b876 |
| UAT-02 | Owner | Add membership plans | Plans appear as 'On sale' with the right price | PASS | Monthly PKR 5,000 Monthly 30 days 0 On sale Stop selling \| Quarterly PKR 13,500 Quarterly 90 days 0 On sale S |
| UAT-03 | Owner | Set gym details and a JazzCash account | Top bar shows the new name; the account is listed | PASS | top bar: UAT Fitness, 2 ways to pay |
| UAT-04 | Owner | Add a front-desk staff member and a trainer | Both listed on Team; both can log in with the right menu | PASS | front desk menu: 11 links, trainer menu: 7 links |
| UAT-05 | Front desk | Register two members (one whose membership has lapsed) | Both appear in the member list | PASS | Ayesha Test ayesha@uat-gym.pk Monthly Active 2026-12-28 No Edit \| Zara Test zara@uat-gym.pk Monthly Expired 2 |
| UAT-06 | Trainer | Schedule a weekly HIIT class (new class type) | Weekly class listed as Running and its sessions in the timetable | PASS | Weekly class added: 9 session(s) created up to Jan 24, 2027. |
| UAT-07 | Trainer | Write a workout plan with exercises | Plan shows its exercises | PASS | 1 Burpee Full body 3 15 60 s Remove |
| UAT-08 | Member | Log in and book tomorrow's class | Shows 'Booked', appears in My bookings and on the dashboard | PASS | You're booked in. See you there! Dashboard upcoming bookings: 1 |
| UAT-09 | Trainer | See who is coming to my class | Member's name listed under 'Bookings for my classes' | PASS | Ayesha Test ayesha@uat-gym.pk HIIT Blast Nov 29, 2026 · 18:00 Confirmed Nov 28, 2026, 10:12 PM  |
| UAT-10 | Front desk | Check the member in and take her fee in cash | Check-in counted; bill paid | PASS | Ayesha Test checked in. Payment of PKR 5000.00 saved for Ayesha Test. The bill is now paid. |
| UAT-11 | Owner | Check today's numbers | Dashboard shows 1 active member, PKR 5,000 revenue, 100% attendance | PASS | Active members 1 1 new · 1 expired in the last 30 days \| Revenue (30 days) PKR 5,000.00 Expected monthly inco |
| UAT-12 | Owner | Move tomorrow's class to another room and time | Member sees the new time when booking | PASS | Nov 29, 2026 · 19:00–19:45 HIIT Blast Hamza Khan Studio B 9 of 10 Booked |
| UAT-13 | Owner | Cancel the class | Member's booking becomes cancelled and she gets a notification | PASS | Cancelled: HIIT Blast on 29 Nov at 19:00 high |
| UAT-14 | Member (lapsed) | Try to book with an expired membership | Warning shown and no Book buttons | PASS | warning shown, booking blocked |
| UAT-15 | Member | Forgot password | Reset link by e-mail works once; new password logs in | PASS | reset and logged in with the new password |
| UAT-16 | Member | Read and clear notifications | Unread count goes to 0 | PASS | 2 unread -> 0 unread |
| UAT-17 | Member | See how to pay the gym | Payments page lists the gym's ways to pay with the JazzCash account | PASS | Cash at desk \| JazzCash: 0300-0000000 (UAT Fitness) |
| UAT-18 | Owner | Generate and read a revenue report | Report completes and its data can be opened | PASS | revenue report opened |
| UAT-19 | Owner | Remove a member who left | Member moves to Inactive; she can no longer see gym data | PASS | removed; her data requests now get 403 |
| UAT-20 | Member | Use the app on a phone | Pages fit a phone screen (no sideways scrolling) | PASS | all member pages fit 390px |

## How to repeat these tests

```bat
rem Python unit + integration tests (with coverage)
coverage run manage.py test && coverage report

rem Start a local server with demo data for the browser tests
python manage.py seed_demo --password "<strong password>"
python manage.py runserver

rem Penetration test (local server only; uses the demo gym + an attacker gym)
python manage.py shell < security/make_pen_env.py
python security/pentest.py http://127.0.0.1:8000 pen_env.json

rem JavaScript unit tests and user acceptance tests (need: npm install playwright)
set FITNEXUS_URL=http://127.0.0.1:8000
node tests/js/base_util.test.js
rem UAT needs a fresh, EMPTY database (it signs up a new gym)
node tests/uat/uat.js
```

Never run the penetration test against a server you do not own.

## Not covered / still to do

- JazzCash / Easypaisa: hashing and callbacks are tested against the documented formats; a real sandbox payment needs the gym's sandbox credentials.
- Load / performance testing and a third-party penetration test before going live.
- Before going live: Content-Security-Policy header (serve Bootstrap from the app's own server first), a long random `DJANGO_SECRET_KEY` (50+ characters), `ADMIN_URL` set to a secret path, HTTPS hosting, PostgreSQL, Celery worker + beat.
