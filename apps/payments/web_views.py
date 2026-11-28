"""Server-rendered Payments page; all data comes from the API in static/js/payments.js."""

from apps.core.views import app_page

payments_page = app_page("payments/payments.html", "Payments", "payments")
