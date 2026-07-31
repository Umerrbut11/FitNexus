"""
Tests for the Payments API (PaymentMethod, Payment, Transaction) and
the centralized recalculate_payment_status() service.
"""

from datetime import date, timedelta

from rest_framework.reverse import reverse
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod, Transaction
from apps.notifications.models import Notification
from apps.payments.services import record_transaction
from apps.tenants.models import Gym


class PaymentsAPITestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.other_gym = Gym.objects.create(name="Rival Gym", slug="rival", email="hello@rival.example")

        self.owner = User.objects.create_user(username="owner", email="owner@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.owner, role="owner")

        self.manager = User.objects.create_user(username="manager", email="manager@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.manager, role="manager")

        self.front_desk = User.objects.create_user(username="frontdesk", email="fd@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.front_desk, role="front_desk")

        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")

        self.other_member = User.objects.create_user(
            username="othermember", email="othermember@ironclad.example", password="x"
        )
        GymMembership.objects.create(gym=self.gym, user=self.other_member, role="member")

        self.other_gym_owner = User.objects.create_user(
            username="rivalowner", email="owner@rival.example", password="x"
        )
        GymMembership.objects.create(gym=self.other_gym, user=self.other_gym_owner, role="owner")

        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym,
            user=self.member,
            plan=self.plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )
        self.other_membership = Membership.objects.create(
            gym=self.gym,
            user=self.other_member,
            plan=self.plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )
        self.other_gym_plan = MembershipPlan.objects.create(
            gym=self.other_gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )
        self.other_gym_membership = Membership.objects.create(
            gym=self.other_gym,
            user=self.other_gym_owner,
            plan=self.other_gym_plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )

        self.payment_method = PaymentMethod.objects.create(gym=self.gym, method_type="cash", display_name="Cash")
        self.other_gym_payment_method = PaymentMethod.objects.create(
            gym=self.other_gym, method_type="cash", display_name="Cash"
        )

        self.payment = Payment.objects.create(
            gym=self.gym, membership=self.membership, amount_due="100.00", due_date=date.today()
        )
        self.other_member_payment = Payment.objects.create(
            gym=self.gym, membership=self.other_membership, amount_due="50.00", due_date=date.today()
        )

    def _auth(self, user, host="ironclad.fitnexus.com"):
        self.client.force_authenticate(user=user)
        self.client.credentials(HTTP_HOST=host)

    # --- auth / tenant gating ------------------------------------------------

    def test_unauthenticated_denied(self):
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        resp = self.client.get(reverse("v1:payment-list"))
        self.assertEqual(resp.status_code, 401)

    def test_no_resolved_tenant_denied(self):
        self.client.force_authenticate(user=self.owner)
        self.client.credentials(HTTP_HOST="localhost")
        resp = self.client.get(reverse("v1:payment-list"))
        self.assertEqual(resp.status_code, 403)

    # --- PaymentMethod: catalog read (everyone), write (Owner/Manager only) -----

    def test_any_role_can_list_payment_methods(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:paymentmethod-list"))
        self.assertEqual(resp.status_code, 200)

    def test_owner_can_create_payment_method(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:paymentmethod-list"), {"method_type": "bank_transfer", "display_name": "Bank Transfer"}
        )
        self.assertEqual(resp.status_code, 201)

    def test_front_desk_cannot_create_payment_method(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:paymentmethod-list"), {"method_type": "bank_transfer", "display_name": "Bank Transfer"}
        )
        self.assertEqual(resp.status_code, 403)

    def test_member_cannot_create_payment_method(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:paymentmethod-list"), {"method_type": "bank_transfer", "display_name": "Bank Transfer"}
        )
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_payment_method_display_name_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(reverse("v1:paymentmethod-list"), {"method_type": "cash", "display_name": "Cash"})
        self.assertEqual(resp.status_code, 400)

    # --- Payment: staff-vs-self read scoping ------------------------------------

    def test_owner_sees_all_payments_at_gym(self):
        self._auth(self.owner)
        resp = self.client.get(reverse("v1:payment-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 2)

    def test_member_sees_only_own_payment(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:payment-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(self.payment.id))

    def test_member_cannot_retrieve_another_members_payment(self):
        self._auth(self.member)
        resp = self.client.get(reverse("v1:payment-detail", args=[self.other_member_payment.id]))
        self.assertEqual(resp.status_code, 404)

    # --- Payment: create (Owner/Manager/FrontDesk), immutable after -------------

    def test_front_desk_can_create_payment(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:payment-list"),
            {"membership": str(self.membership.id), "amount_due": "50.00", "due_date": str(date.today())},
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "pending")

    def test_member_cannot_create_payment(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:payment-list"),
            {"membership": str(self.membership.id), "amount_due": "50.00", "due_date": str(date.today())},
        )
        self.assertEqual(resp.status_code, 403)

    def test_payment_status_not_client_settable_on_create(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:payment-list"),
            {
                "membership": str(self.membership.id),
                "amount_due": "50.00",
                "due_date": str(date.today()),
                "status": "paid",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "pending")

    def test_payment_cannot_be_patched(self):
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:payment-detail", args=[self.payment.id]), {"amount_due": "999.00"})
        self.assertEqual(resp.status_code, 405)

    def test_payment_for_cross_tenant_membership_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:payment-list"),
            {
                "membership": str(self.other_gym_membership.id),
                "amount_due": "50.00",
                "due_date": str(date.today()),
            },
        )
        self.assertEqual(resp.status_code, 400)

    # --- Payment: destroy (Owner/Manager only) -----------------------------------

    def test_front_desk_cannot_delete_payment(self):
        self._auth(self.front_desk)
        resp = self.client.delete(reverse("v1:payment-detail", args=[self.payment.id]))
        self.assertEqual(resp.status_code, 403)

    def test_owner_can_delete_payment(self):
        self._auth(self.owner)
        resp = self.client.delete(reverse("v1:payment-detail", args=[self.payment.id]))
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(Payment.objects.for_tenant(self.gym).filter(pk=self.payment.id).count(), 0)

    # --- Transaction: create charge (Owner/Manager/FrontDesk) --------------------

    def test_front_desk_can_record_charge(self):
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "charge",
                "amount": "40.00",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "partially_paid")

    def test_member_cannot_record_charge(self):
        self._auth(self.member)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "charge",
                "amount": "40.00",
            },
        )
        self.assertEqual(resp.status_code, 403)

    def test_charge_completing_payment_transitions_to_paid_and_notifies(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "charge",
                "amount": "100.00",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "paid")
        notif = Notification.objects.filter(
            gym=self.gym, recipient=self.member, event_type="payment_received"
        ).first()
        self.assertIsNotNone(notif)

    def test_transaction_for_cross_tenant_payment_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.other_member_payment.id),
                "payment_method": str(self.other_gym_payment_method.id),
                "transaction_type": "charge",
                "amount": "10.00",
            },
        )
        self.assertEqual(resp.status_code, 400)

    def test_negative_or_zero_amount_returns_400(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "charge",
                "amount": "0.00",
            },
        )
        self.assertEqual(resp.status_code, 400)

    # --- Transaction: refund restricted to Owner/Manager (core Decision c rule) --

    def test_front_desk_cannot_record_refund(self):
        record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="100.00",
        )
        self._auth(self.front_desk)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "refund",
                "amount": "50.00",
            },
        )
        self.assertEqual(resp.status_code, 403)

    def test_manager_can_record_refund(self):
        record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="100.00",
        )
        self._auth(self.manager)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "refund",
                "amount": "100.00",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "refunded")

    def test_owner_can_record_refund(self):
        record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="100.00",
        )
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "refund",
                "amount": "30.00",
            },
        )
        self.assertEqual(resp.status_code, 201)

    # --- Transaction: immutable, void restricted to Owner/Manager -----------------

    def test_transaction_cannot_be_patched(self):
        txn = record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="40.00",
        )
        self._auth(self.owner)
        resp = self.client.patch(reverse("v1:transaction-detail", args=[txn.id]), {"amount": "999.00"})
        self.assertEqual(resp.status_code, 405)

    def test_transaction_status_not_client_settable(self):
        self._auth(self.owner)
        resp = self.client.post(
            reverse("v1:transaction-list"),
            {
                "payment": str(self.payment.id),
                "payment_method": str(self.payment_method.id),
                "transaction_type": "charge",
                "amount": "10.00",
                "status": "failed",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "completed")

    def test_front_desk_cannot_void_transaction(self):
        txn = record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="40.00",
        )
        self._auth(self.front_desk)
        resp = self.client.delete(reverse("v1:transaction-detail", args=[txn.id]))
        self.assertEqual(resp.status_code, 403)

    def test_owner_voiding_transaction_recalculates_payment_status(self):
        txn = record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="100.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "paid")

        self._auth(self.owner)
        resp = self.client.delete(reverse("v1:transaction-detail", args=[txn.id]))
        self.assertEqual(resp.status_code, 204)

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "pending")

    # --- tenant isolation ----------------------------------------------------------

    def test_other_gym_owner_sees_no_payments_from_this_gym(self):
        self._auth(self.other_gym_owner, host="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:payment-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 0)

    def test_other_gym_owner_sees_no_transactions_from_this_gym(self):
        record_transaction(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            amount="40.00",
        )
        self._auth(self.other_gym_owner, host="rival.fitnexus.com")
        resp = self.client.get(reverse("v1:transaction-list"))
        self.assertEqual(resp.status_code, 200)
        results = resp.data.get("results", resp.data)
        self.assertEqual(len(results), 0)


class PaymentStatusServiceTestCase(APITestCase):
    """
    Direct service-layer tests for the centralized status recalculation
    logic — the core requirement of this milestone (Decision d).
    """

    def setUp(self):
        self.gym = Gym.objects.create(name="Ironclad Fitness", slug="ironclad", email="hello@ironclad.example")
        self.member = User.objects.create_user(username="member", email="member@ironclad.example", password="x")
        GymMembership.objects.create(gym=self.gym, user=self.member, role="member")
        self.plan = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", price="100.00", billing_interval="monthly", duration_days=30
        )
        self.membership = Membership.objects.create(
            gym=self.gym,
            user=self.member,
            plan=self.plan,
            status="active",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=30),
        )
        self.payment_method = PaymentMethod.objects.create(gym=self.gym, method_type="cash", display_name="Cash")
        self.payment = Payment.objects.create(
            gym=self.gym, membership=self.membership, amount_due="100.00", due_date=date.today()
        )

    def test_new_payment_is_pending(self):
        self.assertEqual(self.payment.status, "pending")

    def test_partial_charge_transitions_to_partially_paid(self):
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="40.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "partially_paid")

    def test_full_charge_transitions_to_paid(self):
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="100.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "paid")

    def test_overpayment_still_counts_as_paid(self):
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="150.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "paid")

    def test_full_refund_after_full_payment_transitions_to_refunded(self):
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="100.00",
        )
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="refund", amount="100.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "refunded")

    def test_partial_refund_after_full_payment_transitions_to_partially_paid(self):
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="100.00",
        )
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="refund", amount="30.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "partially_paid")

    def test_failed_transaction_does_not_affect_status(self):
        Transaction.objects.create(
            gym=self.gym,
            payment=self.payment,
            payment_method=self.payment_method,
            transaction_type="charge",
            status="failed",
            amount="100.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "pending")

    def test_multiple_partial_charges_accumulate_correctly(self):
        for amount in ("25.00", "25.00", "25.00"):
            record_transaction(
                gym=self.gym, payment=self.payment, payment_method=self.payment_method,
                transaction_type="charge", amount=amount,
            )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "partially_paid")
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="25.00",
        )
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "paid")

    def test_payment_received_notification_fires_only_once_on_transition_to_paid(self):
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="60.00",
        )
        self.assertEqual(
            Notification.objects.filter(event_type="payment_received", recipient=self.member).count(), 0
        )
        record_transaction(
            gym=self.gym, payment=self.payment, payment_method=self.payment_method,
            transaction_type="charge", amount="40.00",
        )
        self.assertEqual(
            Notification.objects.filter(event_type="payment_received", recipient=self.member).count(), 1
        )
