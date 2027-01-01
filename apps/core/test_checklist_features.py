"""Checklist 2027-01-02: feature flags are enforced by the server, not only hidden on screen."""

from datetime import date, timedelta

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import GymMembership, User
from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod
from apps.tenants.models import Gym

PLAIN_STATIC = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


class FeatureFlagTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_features_endpoint_is_public_and_booleans_only(self):
        self.assertEqual(APIClient().get("/api/v1/features/").json(), {"online_payments": True, "gym_signup": True})
        with override_settings(FEATURE_ONLINE_PAYMENTS=False, FEATURE_GYM_SIGNUP=False):
            self.assertEqual(
                APIClient().get("/api/v1/features/").json(), {"online_payments": False, "gym_signup": False}
            )

    @override_settings(FEATURE_GYM_SIGNUP=False, STORAGES=PLAIN_STATIC)
    def test_signup_switched_off_is_refused_and_the_page_says_so(self):
        client = APIClient(enforce_csrf_checks=False)
        page = client.get("/signup/")
        self.assertContains(page, "New gym sign-ups are closed")
        r = client.post("/api/v1/accounts/web/signup/", {}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("sign-ups are closed", r.json()["detail"])  # the flag, not a CSRF refusal
        self.assertFalse(Gym.objects.exists())

    def test_online_payments_switched_off_refuse_a_checkout(self):
        gym = Gym.objects.create(name="Ironclad", slug="ironclad", email="a@ironclad.example")
        member = User.objects.create_user(username="m", email="m@example.com", password="x")
        GymMembership.objects.create(gym=gym, user=member, role="member")
        plan = MembershipPlan.objects.create(
            gym=gym, name="Monthly", price="5000", billing_interval="monthly", duration_days=30
        )
        membership = Membership.objects.create(
            gym=gym, user=member, plan=plan, status="active",
            start_date=date.today(), end_date=date.today() + timedelta(days=30),
        )
        payment = Payment.objects.create(gym=gym, membership=membership, amount_due="5000", due_date=date.today())
        method = PaymentMethod.objects.create(gym=gym, method_type="jazzcash", display_name="JazzCash")
        client = APIClient()
        client.force_authenticate(user=member)
        client.credentials(HTTP_HOST="ironclad.fitnexus.com")
        with override_settings(FEATURE_ONLINE_PAYMENTS=False):
            r = client.post(
                "/api/v1/gateway/checkout/",
                {"payment_id": str(payment.id), "payment_method_id": str(method.id)},
                format="json",
            )
        self.assertEqual(r.status_code, 503)
        self.assertIn("switched off", r.json()["detail"])
