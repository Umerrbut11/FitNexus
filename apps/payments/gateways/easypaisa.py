"""
Easypaisa (Easypay) hosted checkout.

How it works (two redirects, then a server-to-server check):
  1. The browser posts storeId, amount, postBackURL, orderRefNum, expiryDate,
     autoRedirect, paymentMethod, emailAddr, mobileNum and merchantHashedReq
     to Easypay's Index.jsf.
  2. Easypay sends the browser back to postBackURL (our "step 1" URL) with an
     `auth_token`. We post auth_token + a second postBackURL to Confirm.jsf.
  3. The customer pays; Easypay sends the browser to our "return" URL with
     status / desc / orderRefNumber.

merchantHashedReq:
  plain = "amount=..&autoRedirect=..&emailAddr=..&expiryDate=..&mobileNum=..
           &orderRefNum=..&paymentMethod=..&postBackURL=..&storeId=.."
          (keys in alphabetical order, key=value joined with "&")
  merchantHashedReq = base64( AES-128-ECB(key = the store's 16-character hash key,
                                          PKCS#7 padding, plain) )

IMPORTANT: the browser's final redirect (step 3) is NOT signed, so anyone could
fake "status=0000". FitNexus never trusts it. A payment is marked paid only after
asking Easypay directly (the Inquire Transaction API, with the merchant's API
username and password). If inquiry is not configured or not reachable, the
checkout stays "awaiting verification" and staff confirm it from the Easypaisa
merchant portal.

Store ID, hash key and API credentials come from the environment
(settings.PAYMENT_GATEWAYS["easypaisa"]), never from the database.
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.request
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.conf import settings
from django.utils import timezone

from apps.core.circuit import CircuitOpenError, easypaisa_inquiry

from .base import (
    CheckoutRedirect,
    GatewayError,
    GatewayResult,
    GatewayUnavailableError,
    PaymentGateway,
)

logger = logging.getLogger(__name__)

PKT = ZoneInfo("Asia/Karachi")
BASE_URLS = {
    "sandbox": "https://easypaystg.easypaisa.com.pk",
    "production": "https://easypay.easypaisa.com.pk",
}
INDEX_PATH = "/easypay/Index.jsf"
CONFIRM_PATH = "/easypay/Confirm.jsf"
DEFAULT_INQUIRY_PATH = "/easypay-service/rest/v4/inquire-transaction"
PAID_CODES = {"0000"}


def easypaisa_config() -> dict:
    cfg = getattr(settings, "PAYMENT_GATEWAYS", {}).get("easypaisa", {})
    if not (cfg.get("store_id") and cfg.get("hash_key")):
        raise GatewayUnavailableError("Easypaisa is not configured (EASYPAISA_STORE_ID, EASYPAISA_HASH_KEY).")
    if len(cfg["hash_key"].encode()) != 16:
        raise GatewayUnavailableError("EASYPAISA_HASH_KEY must be exactly 16 characters (AES-128).")
    return cfg


def format_amount(amount: Decimal) -> str:
    """Easypay amount with a decimal point: 1500 -> "1500.0", 1500.5 -> "1500.5", 99.99 -> "99.99"."""
    amount = Decimal(amount).quantize(Decimal("0.01"))
    return f"{amount:.1f}" if amount == amount.quantize(Decimal("0.1")) else f"{amount:.2f}"


def hashed_request(fields: dict, hash_key: str) -> str:
    """merchantHashedReq for the given request fields (see module docstring)."""
    plain = "&".join(f"{key}={fields[key]}" for key in sorted(fields) if key != "merchantHashedReq")
    padder = padding.PKCS7(128).padder()
    data = padder.update(plain.encode()) + padder.finalize()
    encryptor = Cipher(algorithms.AES(hash_key.encode()), modes.ECB()).encryptor()  # nosec B305 - required by Easypay
    return base64.b64encode(encryptor.update(data) + encryptor.finalize()).decode()


def _decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return None


class EasypaisaGateway(PaymentGateway):
    provider = "easypaisa"

    def __init__(self, config: dict | None = None):
        self.config = config or easypaisa_config()
        env = "production" if self.config.get("environment") == "production" else "sandbox"
        self.base_url = BASE_URLS[env]

    def create_checkout(self, *, checkout, return_url, customer=None) -> CheckoutRedirect:
        """`return_url` here is our step-1 URL (it receives the auth_token)."""
        customer = customer or {}
        expiry = timezone.now().astimezone(PKT) + timedelta(hours=int(self.config.get("expiry_hours", 24)))
        fields = {
            "amount": format_amount(checkout.amount),
            "autoRedirect": "1",
            "emailAddr": str(customer.get("email", ""))[:100],
            "expiryDate": expiry.strftime("%Y%m%d %H%M%S"),
            "mobileNum": str(customer.get("mobile", ""))[:11],
            "orderRefNum": checkout.reference,
            "paymentMethod": self.config.get("payment_method", ""),  # empty: customer picks
            "postBackURL": return_url,
            "storeId": self.config["store_id"],
        }
        fields["merchantHashedReq"] = hashed_request(fields, self.config["hash_key"])
        return CheckoutRedirect(action_url=self.base_url + INDEX_PATH, fields=fields)

    def confirm_redirect(self, *, auth_token: str, return_url: str) -> CheckoutRedirect:
        """Step 2: send the browser on to Confirm.jsf with the token Easypay gave us."""
        return CheckoutRedirect(
            action_url=self.base_url + CONFIRM_PATH,
            fields={"auth_token": auth_token, "postBackURL": return_url},
        )

    @property
    def can_inquire(self) -> bool:
        return bool(self.config.get("api_username") and self.config.get("api_password"))

    def inquire(self, reference: str) -> GatewayResult:
        """
        Ask Easypay directly what happened to this order (server-to-server).
        Raises GatewayError if inquiry is not configured or the call fails.
        """
        if not self.can_inquire:
            raise GatewayUnavailableError("Easypaisa status inquiry is not configured.")
        url = self.config.get("inquiry_url") or self.base_url + DEFAULT_INQUIRY_PATH
        if not url.startswith("https://"):
            raise GatewayUnavailableError("EASYPAISA_INQUIRY_URL must be an https:// URL.")
        credentials = base64.b64encode(
            f"{self.config['api_username']}:{self.config['api_password']}".encode()
        ).decode()
        body = json.dumps(
            {
                "orderId": reference,
                "storeId": self.config["store_id"],
                "accountNum": self.config.get("account_number", ""),
            }
        ).encode()
        request = urllib.request.Request(  # noqa: S310 - fixed https URL from settings
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "Credentials": credentials},
        )
        # Circuit breaker (checklist 2027-01-02): after 3 failures in a row, don't wait 15 s each
        # time for 2 minutes; the payment just stays pending and is asked about again later.
        try:
            easypaisa_inquiry.check()
        except CircuitOpenError as exc:
            raise GatewayError(f"Easypaisa status inquiry paused: {exc}") from exc
        try:
            with urllib.request.urlopen(request, timeout=15) as response:  # nosec B310 - https only, checked above
                data = json.loads(response.read().decode() or "{}")
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            easypaisa_inquiry.failure()
            logger.warning("Easypaisa inquiry failed for %s: %s", reference, type(exc).__name__)
            raise GatewayError("Easypaisa status inquiry failed.") from exc
        easypaisa_inquiry.success()
        return self.parse_inquiry(reference, data)

    @staticmethod
    def parse_inquiry(reference: str, data: dict) -> GatewayResult:
        code = str(data.get("responseCode", "")).strip()
        txn_status = str(data.get("transactionStatus", "")).strip().upper()
        order_id = str(data.get("orderId", reference)).strip()
        if order_id and order_id != reference:
            raise GatewayError("Easypaisa inquiry answered for a different order.")
        if code in PAID_CODES and txn_status == "PAID":
            outcome = "paid"
        elif code in PAID_CODES and txn_status in {"PENDING", "INITIATED", ""}:
            outcome = "pending"
        else:
            outcome = "failed"
        return GatewayResult(
            reference=reference,
            outcome=outcome,
            amount=_decimal(data.get("transactionAmount")),
            code=code or txn_status,
            message=str(data.get("responseDesc", ""))[:255],
            gateway_reference=str(data.get("transactionId", ""))[:100],
            raw={k: v for k, v in data.items() if isinstance(v, (str, int, float, bool)) or v is None},
        )
