FITNEXUS STEP 2.1 - LOGIN + JWT AUTHENTICATION
================================================

WHAT THIS UPDATE CHANGES
------------------------
1. Adds /login/ as a server-rendered FitNexus login page.
2. Uses the EXISTING POST /api/v1/accounts/login/ JWT endpoint.
3. Stores the returned access and refresh tokens in sessionStorage.
4. Stores the entered email and optional local-development Gym UUID in sessionStorage.
5. Redirects to /app/ after successful login.
6. Protects /app/ in the browser: missing/expired tokens send the user back to /login/.
7. Refreshes an expiring access token using the EXISTING POST /api/v1/accounts/refresh/ endpoint.
8. Connects Logout to the EXISTING POST /api/v1/accounts/logout/ endpoint and clears local auth data.
9. Makes the application top bar display the signed-in email instead of Guest.
10. Keeps the existing API routes and API authentication implementation unchanged.

WHY GYM ID EXISTS
-----------------
The API is tenant-scoped. In production, the existing TenantMiddleware can resolve
an active gym from the subdomain. Localhost does not provide a useful gym subdomain,
so the login page has an optional Gym ID field for local development.

IMPORTANT SECURITY NOTE
-----------------------
This browser MVP uses sessionStorage rather than localStorage. Tokens are not placed
in URLs and are cleared when the browser session ends or the user logs out.
For a hardened production deployment, an HttpOnly-cookie/BFF approach should be
considered before exposing the application publicly.

FILES
-----
apps/accounts/web_views.py
config/urls.py
static/js/auth.js
static/js/base.js
templates/accounts/login.html
templates/base.html
templates/core/_topbar.html
templates/core/app_shell.html
static/css/base.css

INSTALL
-------
1. Extract this ZIP into the FitNexus project root.
2. Allow overwrite of the listed files.
3. Run:
   python manage.py check
4. Run:
   python manage.py runserver
5. Open:
   http://127.0.0.1:8000/login/

DO NOT rerun the full 355-test suite for this UI-only step unless manage.py check
or the login verification exposes a backend regression.

EXPECTED RESULT
---------------
- / returns the same API-running JSON.
- /login/ shows the FitNexus sign-in page.
- Correct credentials call the existing JWT API and redirect to /app/.
- /app/ without stored tokens redirects back to /login/.
- Logout calls the existing blacklist endpoint and returns to /login/.
