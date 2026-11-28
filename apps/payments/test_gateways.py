"""
Tests for online checkout through JazzCash and Easypaisa.

The two signature vectors below were cross-checked against independent
implementations (the jazzcash-checkout npm package's algorithm in Node.js, and
`openssl enc -aes-128-ecb`), not just against this code.
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import (
    GatewayCheckout,
    Membership,
    MembershipPlan,
    Payment,
    PaymentMethod,
    Transaction,
)
from apps.payments.gateways.base import GatewayError
from apps.payments.gateways.easypaisa import EasypaisaGateway, format_amount, hashed_request
from apps.payments.gateways.jazzcash import secure_hash, to_paisa
from apps.tenants.models import Gym

JAZZCASH = {
    "environment": "sandbox",
    "merchant_id": "MC12345",
    "password": "pass123",
    "integrity_salt": "SALT123XYZ",
    "txn_type": "",
    "expiry_hours": 24,
}
EASYPAISA = {
    "environment": "sandbox",
    "store_id": "12345",
    "hash_key": "ABCDEFGHIJKLMNOP",
    "payment_method": "",
    "expiry_hours": 24,
    "api_username": "",
    "api_password": "",
    "account_number": "",
    "inquiry_url": "",
}
EASYPAISA_WITH_INQUIRY = {**EASYPAISA, "api_username": "apiuser", "api_password": "apipass"}
GATEWAYS = {"jazzcash": JAZZCASH, "easypaisa": EASYPAISA}


class SignatureVectorTests(SimpleTestCase):
    def test_jazzcash_secure_hash_matches_reference_implementation(self):
        fields = {
            "pp_Amount": "150000", "pp_BankID": "", "pp_BillReference": "T0123456789ABCDEF012",
            "pp_Description": "FitNexus payment T0123456789ABCDEF012", "pp_Language": "EN",
            "pp_MerchantID": "MC12345", "pp_Password": "pass123", "pp_ProductID": "",
            "pp_ReturnURL": "https://app.example.com/api/v1/gateway/jazzcash/return/",
            "pp_TxnCurrency": "PKR", "pp_TxnDateTime": "20261128150000",
            "pp_TxnExpiryDateTime": "20261129150000", "pp_TxnRefNo": "T0123456789ABCDEF012",
            "pp_TxnType": "", "pp_Version": "1.1", "ppmpf_1": "member@example.com",
            "ppmpf_2": "", "ppmpf_3": "", "ppmpf_4": "", "ppmpf_5": "", "pp_SubMerchantID": "",
        }
        self.assertEqual(
            secure_hash(fields, "SALT123XYZ"),
            "F82FAB3E2F45E0040A9A4BC7A2D6318F33F0D301A55F62CDF6F299367D8811A5",
        )

    def test_easypaisa_hashed_request_matches_openssl(self):
        fields = {
            "amount": "1500.0", "autoRedirect": "1", "emailAddr": "member@example.com",
            "expiryDate": "20261129 150000", "mobileNum": "03001234567",
            "orderRefNum": "E0123456789ABCDEF012", "paymentMethod": "",
            "postBackURL": "https://app.example.com/api/v1/gateway/easypaisa/step1/?ref=E0123456789ABCDEF012",
            "storeId": "12345",
        }
        self.assertEqual(
            hashed_request(fields, "ABCDEFGHIJKLMNOP"),
            "6rbjSXpuOKaDIhNrw0OYeKeuLkmnDd1Lyp9i6whY/6iEK7PXG+9vVcby6+q1b1bcrl6dn9e8YOW+jdKHmtsLJWO+brgluFYLUiBO"
            "vAMfCpvtTKr5AShnAJ+FfdknHHQyUzgNCcIrWuhSs1Fp5SB/C1hyyO4EWnvRaImLJaL3HqOrpvdig0m7yDCWJdkiUP1RIVhpM0x5"
            "DYMFPhm3v3cOVxOIEu0kVPePwBr7s37sZaJSXbJ0pPm5f0d9ANlEbnwIANId9bCYCB2bDaQ/NnUGfGmrT5ThRiWetT6CounW3Nw9"
            "zoYukI/66QsfbbpKbh5LZ8yKL0xJjr3GO6QcM+iBkFB9q6VjQ1/kS5bTLshT4q0=",
        )

    def test_amount_formats(self):
        self.assertEqual(to_paisa(Decimal("1500.50")), "150050")
        self.assertEqual(to_paisa(Decimal("100")), "10000")
        self.assertEqual(format_amount(Decimal("1500")), "1500.0")
        self.assertEqual(format_amount(Decimal("99.99")), "99.99")

    def test_easypaisa_inquiry_for_another_order_is_rejected(self):
        with self.assertRaises(GatewayError):
            EasypaisaGateway.parse_inquiry("E1", {"responseCode": "0000", "orderId": "E2"})


@override_settings(PAYMENT_GATEWAYS=GATEWAYS, PAYMENT_CALLBACK_BASE_URL="https://app.example.com")
class CheckoutFlowTests(APITestCase):
    def setUp(self):
        cache.clear()  # rate-limit counters live in the cache
        self.client = APIClient()
        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")
        self.owner = self._user("owner", self.gym, "owner")
        self.front_desk = self._user("frontdesk", self.gym, "front_desk")
        self.member = self._user("member", self.gym, "member")
        self.other_member = self._user("othermember", self.gym, "member")
        self.rival_owner = self._user("rivalowner", self.other_gym, "owner")

        plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="1500.00", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym, user=self.member, plan=plan, status="pending",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        other_membership = Membership.objects.create(
            gym=self.gym, user=self.other_member, plan=plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        self.payment = Payment.objects.create(
            gym=self.gym, membership=self.membership, amount_due="1500.00", due_date=date.today()
        )
        self.other_payment = Payment.objects.create(
            gym=self.gym, membership=other_membership, amount_due="1500.00", due_date=date.today()
        )
        self.jazzcash = PaymentMethod.objects.create(gym=self.gym, method_type="jazzcash", display_name="JazzCash")
        self.easypaisa = PaymentMethod.objects.create(gym=self.gym, method_type="easypaisa", display_name="Easypaisa")
        self.cash = PaymentMethod.objects.create(gym=self.gym, method_type="cash", display_name="Cash")
        self.rival_jazzcash = PaymentMethod.objects.create(
            gym=self.other_gym, method_type="jazzcash", display_name="JazzCash"
        )

    def _user(self, name, gym, role):
        user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
        GymMembership.objects.create(gym=gym, user=user, role=role)
        return user

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    def _start(self, user, payment, method):
        self._auth(user)
        return self.client.post(
            reverse("v1:gateway-checkout"),
            {"payment_id": str(payment.id), "payment_method_id": str(method.id)},
        )

    def _jazzcash_return(self, checkout, *, code="000", amount=None, **overrides):
        fields = {
            "pp_Version": "1.1", "pp_TxnType": "MWALLET", "pp_Language": "EN",
            "pp_MerchantID": JAZZCASH["merchant_id"], "pp_SubMerchantID": "", "pp_BankID": "",
            "pp_ProductID": "", "pp_TxnRefNo": checkout.reference,
            "pp_Amount": amount or to_paisa(checkout.amount), "pp_TxnCurrency": "PKR",
            "pp_TxnDateTime": "20261128150000", "pp_BillReference": checkout.reference,
            "pp_ResponseCode": code, "pp_ResponseMessage": "Thank you for using JazzCash.",
            "pp_RetreivalReferenceNo": "261128123456", "pp_AuthCode": "", "pp_SettlementExpiry": "",
            "ppmpf_1": "", "ppmpf_2": "", "ppmpf_3": "", "ppmpf_4": "", "ppmpf_5": "",
        }
        fields.update(overrides)
        fields["pp_SecureHash"] = secure_hash(fields, JAZZCASH["integrity_salt"])
        return fields

    def _post_return(self, fields, tamper=None):
        self.client.logout()
        self.client.credentials()
        if tamper:
            fields = {**fields, **tamper}
        return self.client.post(reverse("v1:jazzcash-return"), fields, format="multipart")

    # --- starting a checkout ---------------------------------------------------

    def test_member_starts_jazzcash_checkout_with_signed_form(self):
        resp = self._start(self.member, self.payment, self.jazzcash)
        self.assertEqual(resp.status_code, 201, resp.data)
        fields = resp.data["redirect"]["fields"]
        self.assertIn("sandbox.jazzcash.com.pk", resp.data["redirect"]["action_url"])
        self.assertEqual(fields["pp_Amount"], "150000")
        self.assertEqual(fields["pp_ReturnURL"], "https://app.example.com/api/v1/gateway/jazzcash/return/")
        self.assertEqual(fields["pp_SecureHash"], secure_hash(fields, JAZZCASH["integrity_salt"]))
        checkout = GatewayCheckout.objects.get(reference=fields["pp_TxnRefNo"])
        self.assertEqual(checkout.amount, Decimal("1500.00"))
        self.assertEqual(checkout.status, GatewayCheckout.Status.INITIATED)
        self.assertEqual(len(checkout.reference), 20)

    def test_member_cannot_pay_someone_elses_payment(self):
        resp = self._start(self.member, self.other_payment, self.jazzcash)
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(GatewayCheckout.objects.exists())

    def test_other_gyms_payment_method_is_not_usable(self):
        resp = self._start(self.member, self.payment, self.rival_jazzcash)
        self.assertEqual(resp.status_code, 404)

    def test_cash_method_has_no_online_checkout(self):
        resp = self._start(self.member, self.payment, self.cash)
        self.assertEqual(resp.status_code, 400)

    def test_only_the_outstanding_amount_is_charged(self):
        Transaction.objects.create(
            gym=self.gym, payment=self.payment, payment_method=self.cash,
            amount="500.00", status="completed",
        )
        resp = self._start(self.member, self.payment, self.jazzcash)
        self.assertEqual(resp.data["checkout"]["amount"], "1000.00")

    def test_fully_paid_payment_cannot_start_checkout(self):
        Transaction.objects.create(
            gym=self.gym, payment=self.payment, payment_method=self.cash,
            amount="1500.00", status="completed",
        )
        self.assertEqual(self._start(self.member, self.payment, self.jazzcash).status_code, 400)

    def test_non_pkr_payment_is_refused(self):
        self.payment.currency = "USD"
        self.payment.save()
        self.assertEqual(self._start(self.member, self.payment, self.jazzcash).status_code, 400)

    @override_settings(PAYMENT_GATEWAYS={"jazzcash": {}, "easypaisa": {}})
    def test_unconfigured_gateway_answers_503(self):
        self.assertEqual(self._start(self.member, self.payment, self.jazzcash).status_code, 503)
        self.assertFalse(GatewayCheckout.objects.exists())

    # --- JazzCash return -------------------------------------------------------

    def _new_checkout(self, method=None):
        resp = self._start(self.member, self.payment, method or self.jazzcash)
        return GatewayCheckout.objects.get(pk=resp.data["checkout"]["id"])

    def test_valid_jazzcash_return_marks_paid_and_activates_membership(self):
        checkout = self._new_checkout()
        resp = self._post_return(self._jazzcash_return(checkout))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(checkout.reference, resp["Location"])
        checkout.refresh_from_db()
        self.payment.refresh_from_db()
        self.membership.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.PAID)
        self.assertEqual(self.payment.status, Payment.Status.PAID)
        self.assertEqual(self.membership.status, Membership.Status.ACTIVE)
        self.assertEqual(checkout.transaction.reference_number, checkout.reference)
        self.assertNotIn("pp_Password", checkout.raw_response)

    def test_tampered_jazzcash_return_is_ignored(self):
        checkout = self._new_checkout()
        fields = self._jazzcash_return(checkout, code="101")
        self._post_return(fields, tamper={"pp_ResponseCode": "000"})  # flip "failed" to "paid"
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.INITIATED)
        self.assertFalse(Transaction.objects.filter(payment=self.payment).exists())

    def test_unsigned_jazzcash_return_is_ignored(self):
        checkout = self._new_checkout()
        fields = self._jazzcash_return(checkout)
        fields.pop("pp_SecureHash")
        self._post_return(fields)
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.INITIATED)

    def test_signed_return_with_a_smaller_amount_is_rejected(self):
        checkout = self._new_checkout()
        self._post_return(self._jazzcash_return(checkout, amount="100"))  # Rs 1 instead of Rs 1,500
        checkout.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.FAILED)
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertFalse(Transaction.objects.filter(payment=self.payment).exists())

    def test_repeated_return_credits_only_once(self):
        checkout = self._new_checkout()
        fields = self._jazzcash_return(checkout)
        self._post_return(fields)
        self._post_return(fields)
        self.assertEqual(Transaction.objects.filter(payment=self.payment).count(), 1)

    def test_failed_and_pending_codes(self):
        failed = self._new_checkout()
        self._post_return(self._jazzcash_return(failed, code="101"))
        failed.refresh_from_db()
        self.assertEqual(failed.status, GatewayCheckout.Status.FAILED)

        pending = self._new_checkout()
        self._post_return(self._jazzcash_return(pending, code="124"))
        pending.refresh_from_db()
        self.assertEqual(pending.status, GatewayCheckout.Status.PENDING)
        self.assertFalse(Transaction.objects.filter(payment=self.payment).exists())

    def test_result_for_another_merchant_is_rejected(self):
        checkout = self._new_checkout()
        self._post_return(self._jazzcash_return(checkout, pp_MerchantID="OTHER"))
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.INITIATED)

    @override_settings(
        STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }
    )
    def test_result_page_shows_status(self):
        checkout = self._new_checkout()
        self._post_return(self._jazzcash_return(checkout))
        page = self.client.get(reverse("payment-result"), {"ref": checkout.reference})
        self.assertContains(page, "Payment received")

    # --- Easypaisa ---------------------------------------------------------------

    def test_easypaisa_checkout_and_confirm_step(self):
        resp = self._start(self.member, self.payment, self.easypaisa)
        self.assertEqual(resp.status_code, 201, resp.data)
        fields = resp.data["redirect"]["fields"]
        self.assertTrue(resp.data["redirect"]["action_url"].endswith("/easypay/Index.jsf"))
        self.assertEqual(fields["amount"], "1500.0")
        self.assertEqual(fields["merchantHashedReq"], hashed_request(fields, EASYPAISA["hash_key"]))
        reference = fields["orderRefNum"]

        self.client.logout()
        step1 = self.client.get(reverse("v1:easypaisa-step1"), {"ref": reference, "auth_token": "tok123"})
        self.assertEqual(step1.status_code, 200)
        self.assertContains(step1, "/easypay/Confirm.jsf")
        self.assertContains(step1, "tok123")

    def test_easypaisa_redirect_saying_paid_is_not_trusted_without_inquiry(self):
        checkout = self._new_checkout(self.easypaisa)
        self.client.logout()
        resp = self.client.get(
            reverse("v1:easypaisa-return"),
            {"ref": checkout.reference, "status": "0000", "desc": "0000", "orderRefNumber": checkout.reference},
        )
        self.assertEqual(resp.status_code, 302)
        checkout.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.AWAITING_VERIFICATION)
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    @override_settings(PAYMENT_GATEWAYS={"jazzcash": JAZZCASH, "easypaisa": EASYPAISA_WITH_INQUIRY})
    def test_easypaisa_return_verified_by_inquiry(self):
        checkout = self._new_checkout(self.easypaisa)
        answer = {
            "responseCode": "0000", "transactionStatus": "PAID", "orderId": checkout.reference,
            "transactionAmount": "1500.0", "transactionId": "EP123",
        }
        with mock.patch.object(
            EasypaisaGateway, "inquire",
            lambda self, ref: EasypaisaGateway.parse_inquiry(ref, answer),
        ):
            self.client.logout()
            self.client.get(reverse("v1:easypaisa-return"), {"ref": checkout.reference})
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.PAID)
        self.assertEqual(checkout.gateway_reference, "EP123")

    @override_settings(PAYMENT_GATEWAYS={"jazzcash": JAZZCASH, "easypaisa": EASYPAISA_WITH_INQUIRY})
    def test_easypaisa_inquiry_saying_unpaid_fails_checkout(self):
        checkout = self._new_checkout(self.easypaisa)
        answer = {"responseCode": "0001", "transactionStatus": "FAILED", "orderId": checkout.reference}
        with mock.patch.object(
            EasypaisaGateway, "inquire", lambda self, ref: EasypaisaGateway.parse_inquiry(ref, answer)
        ):
            self.client.logout()
            self.client.get(reverse("v1:easypaisa-return"), {"ref": checkout.reference, "status": "0000"})
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, GatewayCheckout.Status.FAILED)

    # --- staff verification --------------------------------------------------------

    def test_owner_confirms_by_hand_with_a_note(self):
        checkout = self._new_checkout(self.easypaisa)
        self._auth(self.owner)
        url = reverse("v1:gateway-checkout-verify", args=[checkout.id])
        self.assertEqual(self.client.post(url, {"confirm": True}).status_code, 400)  # note required
        resp = self.client.post(url, {"confirm": True, "note": "Portal txn 998877"})
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["status"], "paid")
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PAID)

    def test_front_desk_and_members_cannot_confirm(self):
        checkout = self._new_checkout(self.easypaisa)
        url = reverse("v1:gateway-checkout-verify", args=[checkout.id])
        for user in (self.front_desk, self.member):
            self._auth(user)
            self.assertEqual(self.client.post(url, {"confirm": True, "note": "x"}).status_code, 403)

    def test_other_gym_cannot_see_or_confirm_checkout(self):
        checkout = self._new_checkout(self.easypaisa)
        self._auth(self.rival_owner, host="rival.fitnexus.com")
        url = reverse("v1:gateway-checkout-verify", args=[checkout.id])
        self.assertEqual(self.client.post(url, {"confirm": True, "note": "x"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("v1:gateway-checkouts")).data, [])

    def test_member_sees_only_own_checkouts(self):
        self._new_checkout()
        self._auth(self.other_member)
        self.assertEqual(self.client.get(reverse("v1:gateway-checkouts")).data, [])
        self._auth(self.member)
        self.assertEqual(len(self.client.get(reverse("v1:gateway-checkouts")).data), 1)

    # --- staff recording by hand still works ------------------------------------------

    def test_staff_can_still_record_a_jazzcash_transfer_by_hand(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id), "payment_method": str(self.jazzcash.id),
                "transaction_type": "charge", "amount": "1500.00", "reference_number": "JC-123",
            },
        )
        self.assertEqual(resp.status_code, 201, resp.data)

    # --- web Payments page -----------------------------------------------------------

    def test_payment_list_has_display_fields_for_the_web_page(self):
        Transaction.objects.create(
            gym=self.gym, payment=self.payment, payment_method=self.cash, amount="500.00", status="completed"
        )
        self._auth(self.member)
        rows = self.client.get(reverse("v1:payment-list")).data["results"]
        self.assertEqual(len(rows), 1)  # a member sees only their own payment
        self.assertEqual(rows[0]["member_email"], "member@example.com")
        self.assertEqual(rows[0]["plan_name"], "Monthly")
        self.assertEqual(rows[0]["outstanding"], "1000.00")

    @override_settings(
        STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }
    )
    def test_payments_page_renders_and_is_linked_from_the_sidebar(self):
        page = self.client.get(reverse("payments-page"))
        self.assertContains(page, "js/payments.js")
        self.assertContains(page, 'data-nav-page="payments"')

