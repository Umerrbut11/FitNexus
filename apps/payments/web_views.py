"""Server-rendered Payments page; all data comes from the API in static/js/payments.js."""

from django.shortcuts import render


def payments_page(request):
    return render(request, "payments/payments.html")
