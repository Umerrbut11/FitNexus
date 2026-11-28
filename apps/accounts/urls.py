from django.urls import path

from apps.accounts.views import LoginView, LogoutView, RefreshView, RegistrationView
from apps.accounts.signup import SignupView
from apps.accounts.web_auth_views import WebLoginView, WebLogoutView, WebRefreshView, WebSessionView

urlpatterns = [
    path("register/", RegistrationView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("refresh/", RefreshView.as_view(), name="refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    # Web app: tokens in HttpOnly cookies (see apps/accounts/cookie_auth.py).
    path("web/login/", WebLoginView.as_view(), name="web-auth-login"),
    path("web/refresh/", WebRefreshView.as_view(), name="web-auth-refresh"),
    path("web/logout/", WebLogoutView.as_view(), name="web-auth-logout"),
    path("web/session/", WebSessionView.as_view(), name="web-auth-session"),
    path("web/signup/", SignupView.as_view(), name="web-auth-signup"),
]
