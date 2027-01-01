from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.accounts.models import GymMembership, User
from apps.core.middleware import TenantMiddleware
from apps.core.permissions import IsTenantScoped
from apps.tenants.models import Gym


class TenantEchoView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsTenantScoped]

    def get(self, request):
        return Response({"tenant_id": str(request.tenant.pk)})


@override_settings(
    ALLOWED_HOSTS=["testserver", ".testserver"],
    # "/" is now the welcome page (brand 2027-01-02): render it without a collected static manifest
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class TenantMiddlewareTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.gym = Gym.objects.create(
            name="Ironclad Fitness",
            slug="ironclad",
            email="ironclad@example.com",
        )

    def resolve_tenant(self, request):
        resolved = {}

        def get_response(middleware_request):
            resolved["tenant"] = middleware_request.tenant
            return HttpResponse()

        TenantMiddleware(get_response)(request)
        return resolved["tenant"]

    def test_resolves_active_tenant_from_subdomain(self):
        tenant = self.resolve_tenant(self.factory.get("/", HTTP_HOST="ironclad.testserver"))

        self.assertEqual(tenant, self.gym)

    def test_resolves_active_tenant_from_header_without_subdomain(self):
        tenant = self.resolve_tenant(
            self.factory.get("/", HTTP_HOST="testserver", HTTP_X_TENANT_ID=str(self.gym.pk))
        )

        self.assertEqual(tenant, self.gym)

    def test_conflicting_subdomain_and_header_returns_bad_request(self):
        other_gym = Gym.objects.create(
            name="Other Fitness",
            slug="other",
            email="other@example.com",
        )

        response = self.client.get(
            "/",
            HTTP_HOST="ironclad.testserver",
            HTTP_X_TENANT_ID=str(other_gym.pk),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unknown_tenant_returns_not_found(self):
        response = self.client.get("/", HTTP_HOST="unknown.testserver")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_inactive_tenant_returns_forbidden(self):
        self.gym.is_active = False
        self.gym.save()

        response = self.client.get("/", HTTP_HOST="ironclad.testserver")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_exempt_route_works_without_tenant(self):
        response = self.client.get("/", HTTP_HOST="testserver")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_tenant_context_is_available_to_protected_drf_view(self):
        user = User.objects.create_user(
            username="member@example.com",
            email="member@example.com",
            password="password123",
        )
        # Security review 2026-11-28: the user must belong to the gym.
        GymMembership.objects.create(gym=self.gym, user=user, role="member")
        request = APIRequestFactory().get("/", HTTP_HOST="ironclad.testserver")
        force_authenticate(request, user=user)

        response = TenantMiddleware(TenantEchoView.as_view())(request)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["tenant_id"], str(self.gym.pk))
