"""Content-Security-Policy header (checklist 2027-01-02).

Only our own files, the pinned Bootstrap / Chart.js files on cdn.jsdelivr.net, and inline <script>
or <style> blocks that carry this request's nonce may run, so a script injected into a page (XSS)
is blocked by the browser. Forms may only be sent to us or to the JazzCash / Easypaisa payment pages.
The Django admin and the API docs (Swagger UI) use inline code of their own, so they get a looser
style/script rule, still without outside sites.

Templates write the nonce with {{ request.csp_nonce }}.
"""

import secrets
from urllib.parse import urlsplit

from apps.payments.gateways import easypaisa, jazzcash

CDN = "https://cdn.jsdelivr.net"


def _origins(urls) -> list[str]:
    return sorted({f"{urlsplit(u).scheme}://{urlsplit(u).netloc}" for u in urls})


GATEWAYS = _origins([*jazzcash.URLS.values(), *easypaisa.BASE_URLS.values()])
LOOSE_PATHS = ("/admin/", "/api/v1/docs/")


def policy(nonce: str, loose: bool = False) -> str:
    inline = "'unsafe-inline'" if loose else f"'nonce-{nonce}'"
    parts = {
        "default-src": "'self'",
        "script-src": f"'self' {inline} {CDN}",
        "style-src": f"'self' {inline} {CDN}",
        "font-src": f"'self' {CDN} data:",
        "img-src": "'self' data: blob:",
        "connect-src": "'self'",
        "form-action": " ".join(["'self'", *GATEWAYS]),
        "frame-ancestors": "'none'",
        "base-uri": "'self'",
        "object-src": "'none'",
    }
    return "; ".join(f"{k} {v}" for k, v in parts.items())


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        response = self.get_response(request)
        loose = request.path.startswith(LOOSE_PATHS)
        response.setdefault("Content-Security-Policy", policy(request.csp_nonce, loose))
        return response
