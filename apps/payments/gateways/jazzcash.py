"""
JazzCash hosted checkout ("Page Redirection", API version 1.1).

How it works:
  1. FitNexus builds a form of pp_* fields, signs it with pp_SecureHash and the
     browser posts it to JazzCash's merchant form page.
  2. The customer pays on JazzCash's own page (mobile wallet, card or voucher).
  3. JazzCash posts the result back to our pp_ReturnURL, again signed with
     pp_SecureHash.

pp_SecureHash (both directions):
  message = IntegritySalt + "&" + the values of all NON-EMPTY pp_* / ppmpf_*
            fields (except pp_SecureHash itself), sorted by field name (ASCII),
            joined with "&"
  hash    = HMAC-SHA256(key=IntegritySalt, message), hex (compared case-insensitively)

Only pp_ResponseCode "000" counts as paid. "124" (voucher issued, not yet paid)
and "157" (awaiting customer confirmation) are pending. Everything else failed.

Merchant ID, password and integrity salt come from the environment
(settings.PAYMENT_GATEWAYS["jazzcash"]), never from the database.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from .base import (
    CheckoutRedirect,
    GatewayResult,
    GatewayUnavailableError,
    GatewayVerificationError,
    PaymentGateway,
)

PKT = ZoneInfo("Asia/Karachi")
URLS = {
    "sandbox": "https://sandbox.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform/",
    "production": "https://payments.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform/",
}
PAID_CODES = {"000"}
PENDING_CODES = {"124", "157"}
# Never stored with the callback payload.
SECRET_FIELDS = {"pp_Password"}


def jazzcash_config() -> dict:
    cfg = getattr(settings, "PAYMENT_GATEWAYS", {}).get("jazzcash", {})
    if not (cfg.get("merchant_id") and cfg.get("password") and cfg.get("integrity_salt")):
        raise GatewayUnavailableError(
            "JazzCash is not configured (JAZZCASH_MERCHANT_ID, JAZZCASH_PASSWORD, JAZZCASH_INTEGRITY_SALT)."
        )
    return cfg


def secure_hash(fields: dict, integrity_salt: str) -> str:
    """pp_SecureHash for a dict of fields (see module docstring)."""
    values = [
        str(fields[key])
        for key in sorted(fields)
        if key != "pp_SecureHash"
        and (key.startswith("pp_") or key.startswith("ppmpf_"))
        and fields[key] not in (None, "")
    ]
    message = "&".join([integrity_salt, *values])
    return hmac.new(integrity_salt.encode(), message.encode(), hashlib.sha256).hexdigest().upper()


def verify_secure_hash(fields: dict, integrity_salt: str) -> bool:
    received = str(fields.get("pp_SecureHash") or "").strip().upper()
    if not received:
        return False
    return hmac.compare_digest(received, secure_hash(fields, integrity_salt))


def to_paisa(amount: Decimal) -> str:
    """JazzCash wants the amount in paisa, as a whole number: Rs 1,500.50 -> "150050"."""
    return str(int((Decimal(amount) * 100).quantize(Decimal("1"))))


def from_paisa(value) -> Decimal | None:
    try:
        return (Decimal(str(value)) / 100).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return None


class JazzCashGateway(PaymentGateway):
    provider = "jazzcash"

    def __init__(self, config: dict | None = None):
        self.config = config or jazzcash_config()

    def create_checkout(self, *, checkout, return_url, customer=None) -> CheckoutRedirect:
        now = timezone.now().astimezone(PKT)
        expiry_hours = int(self.config.get("expiry_hours", 24))
        customer = customer or {}
        fields = {
            "pp_Version": "1.1",
            "pp_TxnType": self.config.get("txn_type", ""),  # empty: customer picks wallet / card / voucher
            "pp_Language": "EN",
            "pp_MerchantID": self.config["merchant_id"],
            "pp_SubMerchantID": "",
            "pp_Password": self.config["password"],
            "pp_BankID": "",
            "pp_ProductID": "",
            "pp_TxnRefNo": checkout.reference,
            "pp_Amount": to_paisa(checkout.amount),
            "pp_TxnCurrency": "PKR",
            "pp_TxnDateTime": now.strftime("%Y%m%d%H%M%S"),
            "pp_BillReference": checkout.reference,
            "pp_Description": f"FitNexus payment {checkout.reference}"[:200],
            "pp_TxnExpiryDateTime": (now + timedelta(hours=expiry_hours)).strftime("%Y%m%d%H%M%S"),
            "pp_ReturnURL": return_url,
            "ppmpf_1": str(customer.get("email", ""))[:100],
            "ppmpf_2": "",
            "ppmpf_3": "",
            "ppmpf_4": "",
            "ppmpf_5": "",
        }
        fields["pp_SecureHash"] = secure_hash(fields, self.config["integrity_salt"])
        url = URLS["production" if self.config.get("environment") == "production" else "sandbox"]
        return CheckoutRedirect(action_url=url, fields=fields)

    def parse_callback(self, data: dict) -> GatewayResult:
        """
        Check the signature of JazzCash's return post and turn it into a result.
        Raises GatewayVerificationError if the signature is missing or wrong.
        """
        fields = {k: (v if isinstance(v, str) else str(v)) for k, v in data.items()}
        if not verify_secure_hash(fields, self.config["integrity_salt"]):
            raise GatewayVerificationError("JazzCash signature (pp_SecureHash) is missing or invalid.")
        if fields.get("pp_MerchantID") and fields["pp_MerchantID"] != self.config["merchant_id"]:
            raise GatewayVerificationError("JazzCash result is for a different merchant.")

        code = fields.get("pp_ResponseCode", "").strip()
        if code in PAID_CODES:
            outcome = "paid"
        elif code in PENDING_CODES:
            outcome = "pending"
        else:
            outcome = "failed"
        return GatewayResult(
            reference=fields.get("pp_TxnRefNo", ""),
            outcome=outcome,
            amount=from_paisa(fields.get("pp_Amount")),
            code=code,
            message=fields.get("pp_ResponseMessage", "")[:255],
            gateway_reference=fields.get("pp_RetreivalReferenceNo", "") or fields.get("pp_AuthCode", ""),
            raw={k: v for k, v in fields.items() if k not in SECRET_FIELDS},
        )
