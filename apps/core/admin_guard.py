"""
Brute-force protection for the Django admin login (penetration test
2026-11-28: /admin/login/ had no limit on password guesses, unlike the API).

After ADMIN_LOGIN_MAX_FAILURES failed logins from one IP address within
ADMIN_LOGIN_WINDOW seconds, further admin login attempts from that address get
HTTP 429 until the window passes. A successful login clears the counter.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib import admin
from django.core.cache import cache
from django.http import HttpResponse


def _key(request) -> str:
    return f"adminlogin:fail:{request.META.get('REMOTE_ADDR', 'unknown')}"


def guarded_admin_login(request, extra_context=None):
    limit = getattr(settings, "ADMIN_LOGIN_MAX_FAILURES", 5)
    window = getattr(settings, "ADMIN_LOGIN_WINDOW", 15 * 60)
    if request.method == "POST" and cache.get(_key(request), 0) >= limit:
        return HttpResponse("Too many failed admin logins. Try again later.", status=429, content_type="text/plain")
    response = admin.site.__class__.login(admin.site, request, extra_context)
    if request.method == "POST":
        if response.status_code == 302 and request.user.is_authenticated:
            cache.delete(_key(request))
        else:
            cache.set(_key(request), cache.get(_key(request), 0) + 1, timeout=window)
    return response


def install():
    admin.site.login = guarded_admin_login
