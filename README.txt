FITNEXUS — LOCAL TENANT DASHBOARD 403 FIX

Problem:
The JWT login succeeds, but dashboard API calls from localhost were missing
the X-Tenant-ID header. FitNexus's TenantMiddleware intentionally resolves
localhost/API tenant context from X-Tenant-ID, so the dashboard then received
HTTP 403.

This package does NOT change:
- Django models
- migrations
- dashboard permissions
- HasGymRole
- TenantMiddleware
- JWT token generation
- database data

File:
static/js/dashboard_tenant_fix.js

IMPORTANT:
Load this script BEFORE dashboard.js, because dashboard.js performs its API
request during page initialization.

In templates/core/app_shell.html, add:

<script src="{% static 'js/dashboard_tenant_fix.js' %}"></script>

immediately BEFORE the existing dashboard.js script tag.

The login page already stores the Gym ID as:
fitnexus.tenantId

For localhost, log in using the gym UUID:
98d90f2e-bce8-41ec-92a2-867b8ce59ccf

After installing:
1. Stop/restart Django if needed.
2. Open the login page.
3. Enter the Gym ID above.
4. Sign in.
5. Hard refresh the dashboard with Ctrl+Shift+R.

Expected terminal result:
GET /api/v1/dashboard/member/ ... 200

You should no longer see:
Forbidden: /api/v1/dashboard/member/
