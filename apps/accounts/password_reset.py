"""
"Forgot password" for the web app, built on Django's own password-reset views.

  /password-reset/                 enter your e-mail; we send a one-time link
  /password-reset/sent/            "check your e-mail" (same page whether or not
                                   the address has an account, so the form can't
                                   be used to find out who has one)
  /password-reset/<uid>/<token>/   choose a new password (link works once and
                                   expires after PASSWORD_RESET_TIMEOUT)
  /password-reset/complete/        done; log in with the new password

Extra protection added here:
  * at most 5 reset requests per hour per IP address and per e-mail address
    (stops someone flooding a person's inbox);
  * after a successful reset every refresh token the person had is
    blacklisted, so any device that was logged in (e.g. a stolen phone) is
    logged out.
"""

from __future__ import annotations

from django.contrib.auth import views as auth_views
from django.core.cache import cache
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

RESET_LIMIT_PER_HOUR = 5


def _over_limit(key: str) -> bool:
    count = cache.get(key, 0)
    if count >= RESET_LIMIT_PER_HOUR:
        return True
    cache.set(key, count + 1, timeout=3600)
    return False


@method_decorator(csrf_protect, name="dispatch")
class RequestResetView(auth_views.PasswordResetView):
    template_name = "registration/reset_request.html"
    email_template_name = "registration/reset_email.txt"
    subject_template_name = "registration/reset_subject.txt"
    success_url = reverse_lazy("password-reset-sent")

    def form_valid(self, form):
        ip = self.request.META.get("REMOTE_ADDR", "unknown")
        email = form.cleaned_data["email"].strip().lower()
        ip_blocked = _over_limit(f"pwreset:ip:{ip}")
        email_blocked = _over_limit(f"pwreset:email:{email}")
        if ip_blocked or email_blocked:
            form.add_error(None, "Too many reset requests. Please wait an hour and try again.")
            return self.form_invalid(form)
        return super().form_valid(form)


class ResetSentView(auth_views.PasswordResetDoneView):
    template_name = "registration/reset_sent.html"


class ChooseNewPasswordView(auth_views.PasswordResetConfirmView):
    template_name = "registration/reset_choose.html"
    success_url = reverse_lazy("password-reset-complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        user = form.user
        for token in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=token)
        return response


class ResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "registration/reset_complete.html"
