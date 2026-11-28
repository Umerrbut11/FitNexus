"""POST /api/v1/payments/record/ — staff record money received at the desk."""

from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod, Transaction
from apps.tenants.models import Gym

URL = "/api/v1/payments/record/"


class RecordPaymentTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        self.rival = Gym.objects.create(name="Rival", slug="rival", email="b@rival.example")

        def person(name, gym, role):
            u = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
            GymMembership.objects.create(gym=gym, user=u, role=role)
            return u

        self.desk = person("desk", self.gym, "front_desk")
        self.trainer = person("coach", self.gym, "trainer")
        self.member = person("member", self.gym, "member")
        rival_member = person("rm", self.rival, "member")
        plan = MembershipPlan.objects.create(gym=self.gym, name="Monthly", price="5000", billing_interval="monthly", duration_days=30)
        rival_plan = MembershipPlan.objects.create(gym=self.rival, name="R", price="10", billing_interval="monthly", duration_days=30)
        self.membership = Membership.objects.create(gym=self.gym, user=self.member, plan=plan, status="active",
                                                    start_date=date.today(), end_date=date.today() + timedelta(days=30))
        self.rival_membership = Membership.objects.create(gym=self.rival, user=rival_member, plan=rival_plan, status="active",
                                                          start_date=date.today(), end_date=date.today() + timedelta(days=30))
        self.client = APIClient()

    def post(self, who=None, **data):
        self.client.force_authenticate(user=who or self.desk)
        self.client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        body = {"membership": str(self.membership.id), "amount": "5000", "method_type": "cash", **data}
        return self.client.post(URL, body, format="json")

    def test_cash_payment_creates_paid_bill_and_counts_as_revenue(self):
        r = self.post()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "paid")
        self.assertEqual(r.data["outstanding"], "0.00")
        txn = Transaction.objects.get(payment_id=r.data["id"])
        self.assertEqual(txn.status, "completed")
        self.assertEqual(txn.payment_method.method_type, "cash")
        self.client.force_authenticate(user=User.objects.create_user(username="o", email="o@x.com", password="x"))
        owner = User.objects.get(username="o")
        GymMembership.objects.create(gym=self.gym, user=owner, role="owner")
        revenue = self.client.get("/api/v1/analytics/revenue/").data["data"]
        self.assertEqual(Decimal(revenue["total_revenue"]), Decimal("5000"))

    def test_pays_off_an_existing_open_bill_in_parts(self):
        bill = Payment.objects.create(gym=self.gym, membership=self.membership, amount_due="5000", due_date=date.today())
        first = self.post(amount="2000", method_type="bank_transfer", reference_number="SLIP-1")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["id"], str(bill.id))
        self.assertEqual(first.data["status"], "partially_paid")
        self.assertEqual(first.data["outstanding"], "3000.00")
        too_much = self.post(amount="4000")
        self.assertEqual(too_much.status_code, 400)
        self.assertIn("3000", str(too_much.data["amount"]))
        rest = self.post(amount="3000")
        self.assertEqual(rest.data["status"], "paid")
        self.assertEqual(Payment.objects.filter(membership=self.membership).count(), 1)

    def test_payment_method_is_created_once_and_reused(self):
        self.post()
        self.post(amount="100")
        self.assertEqual(PaymentMethod.objects.filter(gym=self.gym, method_type="cash").count(), 1)

    def test_invalid_input_refused(self):
        self.assertEqual(self.post(amount="0").status_code, 400)
        self.assertEqual(self.post(amount="-5").status_code, 400)
        self.assertEqual(self.post(method_type="bitcoin").status_code, 400)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_membership_of_another_gym_refused(self):
        r = self.post(membership=str(self.rival_membership.id))
        self.assertEqual(r.status_code, 400)
        self.assertIn("membership", r.data)
        self.assertFalse(Payment.objects.exists())

    def test_only_financial_staff(self):
        self.assertEqual(self.post(who=self.trainer).status_code, 403)
        self.assertEqual(self.post(who=self.member).status_code, 403)
        self.assertFalse(Payment.objects.exists())
