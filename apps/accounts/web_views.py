"""Server-rendered pages for the FitNexus web application."""

from django.views.generic import TemplateView


class LoginPageView(TemplateView):
    """Render the JWT login page; authentication itself is handled by the API."""

    template_name = "accounts/login.html"
