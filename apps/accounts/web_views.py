"""Server-rendered pages for the FitNexus web application."""

from apps.core.views import CsrfTemplateView


class LoginPageView(CsrfTemplateView):
    """Render the login page; the form posts to /api/v1/accounts/web/login/."""

    template_name = "accounts/login.html"


class SignupPageView(CsrfTemplateView):
    """New gym sign-up; the form posts to /api/v1/accounts/web/signup/."""

    template_name = "accounts/signup.html"

