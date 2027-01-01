"""Content-Security-Policy header (checklist 2027-01-02).

Only our own files (Bootstrap, the icons, Chart.js and the fonts are self-hosted in static/vendor
since the brand update of 2027-01-02) and inline <script> or <style> blocks that carry this
request's nonce may run, so a script injected into a page (XSS)
is blocked by the browser. Forms may only be sent to us or to the JazzCash / Easypaisa payment pages.
The Django admin and the API docs (Swagger UI) use inline code of their own, so they get a looser
style/script rule; only the docs page may also load Swagger UI's files from cdn.jsdelivr.net.

Templates write the nonce with {{ request.csp_nonce }}.
"""

import secrets
from urllib.parse import urlsplit

from apps.payments.gateways import easypaisa, jazzcash


def _origins(urls) -> list[str]:
    return sorted({f"{urlsplit(u).scheme}://{urlsplit(u).netloc}" for u in urls})


# The API docs page (Swagger UI from drf-spectacular) loads its own files from this CDN.
DOCS_CDN = "https://cdn.jsdelivr.net"
GATEWAYS = _origins([*jazzcash.URLS.values(), *easypaisa.BASE_URLS.values()])
LOOSE_PATHS = ("/admin/", "/api/v1/docs/")


def policy(nonce: str, loose: bool = False, docs: bool = False) -> str:
    inline = "'unsafe-inline'" if loose else f"'nonce-{nonce}'"
    cdn = f" {DOCS_CDN}" if docs else ""
    parts = {
        "default-src": "'self'",
        "script-src": f"'self' {inline}{cdn}",
        "style-src": f"'self' {inline}{cdn}",
        "font-src": "'self' data:",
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
        docs = request.path.startswith("/api/v1/docs/")
        response.setdefault("Content-Security-Policy", policy(request.csp_nonce, loose, docs))
        return response
