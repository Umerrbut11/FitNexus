"""
Online checkout endpoints for JazzCash and Easypaisa.

Authenticated (JWT + tenant):
    POST /api/v1/gateway/checkout/                    start a checkout -> signed redirect form
    GET  /api/v1/gateway/checkouts/                   list checkouts (staff: all; member: own)
    POST /api/v1/gateway/checkouts/<id>/verify/       owner/manager: re-check or confirm by hand

Called by the customer's browser on its way back from the gateway (no login,
so they trust nothing they receive without verification):
    POST /api/v1/gateway/jazzcash/return/             signed result (pp_SecureHash)
    GET|POST /api/v1/gateway/easypaisa/step1/         receives auth_token -> Confirm.jsf
    GET|POST /api/v1/gateway/easypaisa/return/        unsigned -> server-to-server inquiry
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import HasGymRole
from apps.core.idempotency import idempotent
from apps.core.permissions import IsTenantScoped
from apps.memberships.models import GatewayCheckout, Payment, PaymentMethod
from apps.payments.checkout import (
    CheckoutError,
    apply_result,
    mark_awaiting_verification,
    start_checkout,
)
from apps.payments.gateways.base import (
    GatewayError,
    GatewayResult,
    GatewayUnavailableError,
    GatewayVerificationError,
)
from apps.payments.gateways.easypaisa import EasypaisaGateway
from apps.payments.gateways.jazzcash import JazzCashGateway
from apps.payments.gateways.registry import get_online_gateway

logger = logging.getLogger(__name__)

STAFF_ROLES = ("owner", "manager", "front_desk")
VERIFY_ROLES = ("owner", "manager")


def _absolute(request, name: str, **query) -> str:
    """Absolute callback URL. PAYMENT_CALLBACK_BASE_URL (if set) wins over the request host."""
    path = reverse(f"v1:{name}")
    base = getattr(settings, "PAYMENT_CALLBACK_BASE_URL", "").rstrip("/")
    url = f"{base}{path}" if base else request.build_absolute_uri(path)
    return f"{url}?{urlencode(query)}" if query else url


def _result_page(reference: str = "") -> str:
    url = reverse("payment-result")
    return f"{url}?{urlencode({'ref': reference})}" if reference else url


class CheckoutSerializer(serializers.ModelSerializer):
    payment_id = serializers.UUIDField(source="payment.id", read_only=True)

    class Meta:
        model = GatewayCheckout
        fields = [
            "id", "payment_id", "provider", "reference", "amount", "currency", "status",
            "gateway_code", "gateway_message", "gateway_reference", "created_at", "completed_at",
        ]
        read_only_fields = fields


class StartCheckoutView(APIView):
    """Body: {"payment_id": "<uuid>", "payment_method_id": "<uuid>"}."""

    permission_classes = [IsAuthenticated, IsTenantScoped]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout"

    @idempotent  # checklist 2027-01-02: one checkout per Idempotency-Key
    def post(self, request):
        payment = (
            Payment.objects.for_tenant(request.tenant)
            .select_related("membership")
            .filter(pk=request.data.get("payment_id"))
            .first()
            if _is_uuid(request.data.get("payment_id"))
            else None
        )
        if payment is None:
            return Response({"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND)

        is_staff = HasGymRole(*STAFF_ROLES)().has_permission(request, self)
        if not is_staff and (payment.membership is None or payment.membership.user_id != request.user.id):
            # Same answer as "not found": do not reveal other members' payments.
            return Response({"detail": "Payment not found."}, status=status.HTTP_404_NOT_FOUND)

        method = (
            PaymentMethod.objects.for_tenant(request.tenant)
            .filter(pk=request.data.get("payment_method_id"), is_active=True)
            .first()
            if _is_uuid(request.data.get("payment_method_id"))
            else None
        )
        if method is None:
            return Response({"detail": "Payment method not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            gateway = get_online_gateway(method.method_type)  # raises if not configured
            checkout = start_checkout(payment=payment, payment_method=method, user=request.user)
            if checkout.provider == GatewayCheckout.Provider.JAZZCASH:
                return_url = _absolute(request, "jazzcash-return")
            else:
                return_url = _absolute(request, "easypaisa-step1", ref=checkout.reference)
            customer = {"email": getattr(payment.membership.user, "email", "") if payment.membership else ""}
            redirect_form = gateway.create_checkout(checkout=checkout, return_url=return_url, customer=customer)
        except GatewayUnavailableError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except (CheckoutError, GatewayError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "checkout": CheckoutSerializer(checkout).data,
                "redirect": {
                    "action_url": redirect_form.action_url,
                    "method": redirect_form.method,
                    "fields": redirect_form.fields,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class CheckoutListView(APIView):
    permission_classes = [IsAuthenticated, IsTenantScoped]

    def get(self, request):
        queryset = GatewayCheckout.objects.for_tenant(request.tenant).select_related("payment__membership")
        if not HasGymRole(*STAFF_ROLES)().has_permission(request, self):
            queryset = queryset.filter(payment__membership__user=request.user)
        payment_id = request.query_params.get("payment")
        if payment_id and _is_uuid(payment_id):
            queryset = queryset.filter(payment_id=payment_id)
        return Response(CheckoutSerializer(queryset[:100], many=True).data)


class VerifyCheckoutView(APIView):
    """
    Owner/manager only.
      {}                                  Easypaisa: ask Easypay again (inquiry API).
      {"confirm": true, "note": "..."}    Mark paid by hand after checking the merchant portal.
    """

    permission_classes = [IsAuthenticated, IsTenantScoped, HasGymRole(*VERIFY_ROLES)]

    def post(self, request, pk):
        checkout = GatewayCheckout.objects.for_tenant(request.tenant).filter(pk=pk).first()
        if checkout is None:
            return Response({"detail": "Checkout not found."}, status=status.HTTP_404_NOT_FOUND)
        if checkout.status in (GatewayCheckout.Status.PAID, GatewayCheckout.Status.FAILED):
            return Response(CheckoutSerializer(checkout).data)

        try:
            if request.data.get("confirm") is True:
                note = str(request.data.get("note", "")).strip()[:200]
                if not note:
                    return Response(
                        {"detail": "Add a note with the gateway transaction ID you checked."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                result = GatewayResult(
                    reference=checkout.reference,
                    outcome="paid",
                    amount=checkout.amount,
                    code="MANUAL",
                    message=f"Confirmed by {request.user.email}: {note}"[:255],
                    raw={"confirmed_by": str(request.user.pk), "note": note},
                )
                logger.info("Checkout %s confirmed by hand by user %s", checkout.reference, request.user.pk)
            elif checkout.provider == GatewayCheckout.Provider.EASYPAISA:
                result = EasypaisaGateway().inquire(checkout.reference)
            else:
                return Response(
                    {"detail": "JazzCash results are verified by signature; confirm by hand if needed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            checkout = apply_result(result, provider=checkout.provider)
        except GatewayUnavailableError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except GatewayError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CheckoutSerializer(checkout).data)


class _BrowserCallbackView(APIView):
    """No login: the customer's browser arrives here from the gateway."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "gateway_callback"

    @staticmethod
    def _data(request) -> dict:
        data = request.data if request.method == "POST" else request.query_params
        return {key: data.get(key) for key in data.keys()}


class JazzCashReturnView(_BrowserCallbackView):
    def post(self, request):
        fields = self._data(request)
        reference = str(fields.get("pp_TxnRefNo", ""))[:20]
        try:
            result = JazzCashGateway().parse_callback(fields)
            apply_result(result, provider=GatewayCheckout.Provider.JAZZCASH)
        except GatewayVerificationError as exc:
            logger.warning("Rejected JazzCash return for %s: %s", reference or "?", exc)
            return redirect(_result_page(reference) if reference else _result_page())
        except GatewayError as exc:
            logger.error("JazzCash return could not be processed: %s", exc)
        return redirect(_result_page(reference))

    get = post  # some JazzCash setups return with GET


class EasypaisaStep1View(_BrowserCallbackView):
    """Easypay sends auth_token here; we forward the browser to Confirm.jsf."""

    def post(self, request):
        data = self._data(request)
        reference = str(request.query_params.get("ref", ""))[:20]
        auth_token = str(data.get("auth_token") or "")
        known = GatewayCheckout.objects.filter(
            reference=reference, provider=GatewayCheckout.Provider.EASYPAISA
        ).exists()
        if not (known and auth_token):
            return redirect(_result_page(reference) if known else _result_page())
        try:
            gateway = EasypaisaGateway()
        except GatewayUnavailableError:
            return redirect(_result_page(reference))
        form = gateway.confirm_redirect(
            auth_token=auth_token, return_url=_absolute(request, "easypaisa-return", ref=reference)
        )
        return render(request._request, "payments/redirect.html", {"form": form})

    get = post


class EasypaisaReturnView(_BrowserCallbackView):
    """Unsigned redirect: we only use it as a hint and verify with Easypay directly."""

    def post(self, request):
        data = self._data(request)
        reference = str(request.query_params.get("ref") or data.get("orderRefNumber") or "")[:20]
        checkout = GatewayCheckout.objects.filter(
            reference=reference, provider=GatewayCheckout.Provider.EASYPAISA
        ).first()
        if checkout is None:
            return redirect(_result_page())
        hint = {k: str(v)[:200] for k, v in data.items() if k in {"status", "desc", "orderRefNumber"}}
        try:
            gateway = EasypaisaGateway()
            if gateway.can_inquire:
                apply_result(gateway.inquire(reference), provider=GatewayCheckout.Provider.EASYPAISA)
            else:
                mark_awaiting_verification(reference, provider=GatewayCheckout.Provider.EASYPAISA, raw=hint)
        except GatewayError as exc:
            logger.warning("Easypaisa return for %s not verified yet: %s", reference, exc)
            mark_awaiting_verification(reference, provider=GatewayCheckout.Provider.EASYPAISA, raw=hint)
        return redirect(_result_page(reference))

    get = post


def payment_result_page(request):
    """Plain page the customer lands on. Shows only status and amount of an unguessable reference."""
    reference = str(request.GET.get("ref", ""))[:20]
    checkout = GatewayCheckout.objects.filter(reference=reference).first() if reference else None
    return render(request, "payments/result.html", {"checkout": checkout})


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return False
    return True
