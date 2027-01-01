"""Feature flags (checklist 2027-01-02): switch a feature off in .env, without a code change.

    FEATURE_ONLINE_PAYMENTS=false   members see no Pay button; starting a checkout answers 503
                                    (staff can still record cash and transfers by hand)
    FEATURE_GYM_SIGNUP=false        the public "create your gym" page is closed; signup answers 403

The server enforces every flag; the pages only hide what is off. GET /api/v1/features/ and
templates ({{ features }}) read the same values.
"""

from django.conf import settings
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


def features() -> dict[str, bool]:
    return {
        "online_payments": bool(getattr(settings, "FEATURE_ONLINE_PAYMENTS", True)),
        "gym_signup": bool(getattr(settings, "FEATURE_GYM_SIGNUP", True)),
    }


def features_context(request) -> dict:
    return {"features": features()}


class FeaturesView(APIView):
    """Public on purpose: the sign-up page needs it before anyone logs in. Booleans only."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(features())
