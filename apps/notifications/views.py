"""
Views for the Notifications API.

NotificationViewSet is deliberately narrower than every prior
ModelViewSet in this project: no `create`, no `destroy`. Creation only
ever happens via apps.notifications.services.create_notification()
(Decision D — other apps call the service directly, never this API),
and there's no delete concept here at all — `is_dismissed` already
covers "get this out of my list" without conflating it with actual
deletion.

Every role, including Member, can access their OWN notifications —
this is the first resource in this project where Member gets real API
access, and that's correct: notifications are inherently personal,
there's no "staff sees all" exception the way Trainers/Bookings/etc.
have one, because nobody needs to browse another user's notification
inbox through this API. get_queryset()'s `recipient=request.user`
filter IS the entire access-control model here — no HasGymRole check
is layered on top because none is needed.
"""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole
from apps.core.permissions import IsTenantScoped
from apps.notifications.models import Notification, NotificationPreference
from apps.notifications.serializers import NotificationPreferenceSerializer, NotificationSerializer
from apps.notifications.services import mark_as_dismissed, mark_as_read

# Any real role qualifies — unlike every other app's role-gated write
# actions, there's nothing here that varies by role; the only
# requirement is that the user has SOME active GymMembership at the
# resolved gym at all, matching how every other viewset in this
# project confirms real membership before granting access.
# get_queryset()'s recipient=request.user filter is the resource-level
# access control; this is the gym-level "are you actually part of
# this gym" check that would otherwise be silently missing.
ANY_ROLE = ("owner", "manager", "front_desk", "trainer", "member")


class NotificationViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "patch", "head", "options"]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return (
            Notification.objects.for_tenant(self.request.tenant)
            .filter(recipient=self.request.user)
            .prefetch_related("deliveries")
        )

    def get_permissions(self):
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*ANY_ROLE)()]

    def perform_update(self, serializer):
        """
        Delegates the actual state change to the services layer
        (mark_as_read/mark_as_dismissed) rather than duplicating
        "set the flag, set the timestamp" logic here — those functions
        already persist the change directly (update_fields save), so
        serializer.save() is intentionally NOT called afterward; it
        would be a redundant second write of the same instance.
        serializer.instance is the same object these functions mutate
        in place, so serializer.data in the response already reflects
        the update without any further action.
        """
        instance = serializer.instance
        validated = serializer.validated_data

        if validated.get("is_read") is True and not instance.is_read:
            mark_as_read(instance)
        if validated.get("is_dismissed") is True and not instance.is_dismissed:
            mark_as_dismissed(instance)


class NotificationPreferenceViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationPreferenceSerializer

    def get_queryset(self):
        return NotificationPreference.objects.for_tenant(self.request.tenant).filter(user=self.request.user)

    def get_permissions(self):
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*ANY_ROLE)()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant, user=self.request.user)
