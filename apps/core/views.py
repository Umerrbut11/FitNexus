"""Server-rendered pages of the FitNexus web app.

Every page only renders a template; all data is loaded by the page's script
from the API. `ensure_csrf_cookie` makes sure the browser has the csrftoken
cookie that the cookie-based login needs for every POST/PATCH/DELETE.
"""

from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.generic import TemplateView


def app_page(template_name: str, page_title: str, nav: str = ""):
    """Build a view for one app page (keeps every page wired the same way)."""

    @ensure_csrf_cookie
    def view(request):
        return render(request, template_name, {"page_title": page_title, "nav_page": nav})

    view.__name__ = f"{nav or 'app'}_page"
    return view


app_shell = app_page("core/app_shell.html", "Dashboard", "dashboard")


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfTemplateView(TemplateView):
    pass
