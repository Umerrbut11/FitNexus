"""
Serializers for the Notifications API.

NotificationSerializer is read-mostly: every field describing the
event itself (title, body, category, event_type, priority, metadata,
etc.) is read-only — a Notification's content is fixed at creation via
apps.notifications.services.create_notification(), never editable
through this API. Only `is_read`/`is_dismissed` are client-writable,
and even those are never trusted at face value — the view sets
read_at/dismissed_at server-side via the services layer's
mark_as_read()/mark_as_dismissed(), the same "state transition
timestamps are always server-computed" convention Bookings established
for cancelled_at.

NotificationPreferenceSerializer keeps `gym`/`user` entirely off the
writable surface — both are injected server-side in the view, never
accepted from the client, consistent with every other tenant-scoped
serializer in this project.
"""

from rest_framework import serializers

from apps.notifications.models import Notification, NotificationDelivery, NotificationPreference


class NotificationDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationDelivery
        fields = [
            "id",
            "channel",
            "status",
            "attempt_count",
            "scheduled_at",
            "last_attempted_at",
            "delivered_at",
            "error_message",
        ]
        read_only_fields = fields


class NotificationSerializer(serializers.ModelSerializer):
    deliveries = NotificationDeliverySerializer(many=True, read_only=True)

    class Meta:
        model = Notification
        fields = [
            "id",
            "category",
            "event_type",
            "priority",
            "title",
            "body",
            "action_url",
            "action_label",
            "metadata",
            "is_read",
            "read_at",
            "is_dismissed",
            "dismissed_at",
            "deliveries",
            "created_at",
        ]
        # Only is_read/is_dismissed are ever accepted from a client
        # (see the view's perform_update) — everything else here,
        # including their own *_at timestamps, is server-controlled.
        read_only_fields = [
            "id",
            "category",
            "event_type",
            "priority",
            "title",
            "body",
            "action_url",
            "action_label",
            "metadata",
            "read_at",
            "dismissed_at",
            "deliveries",
            "created_at",
        ]

    def validate(self, attrs):
        """
        Defense in depth beyond the view's own field restriction: even
        if is_read/is_dismissed were ever set to False here, flipping
        a notification back to unread/un-dismissed isn't a supported
        transition — this mirrors Bookings' "members may only
        transition status to cancelled, never any other direction"
        one-way-transition principle, applied here to read/dismiss.
        """
        for field in ("is_read", "is_dismissed"):
            if field in attrs and attrs[field] is False:
                raise serializers.ValidationError({field: f"{field} cannot be set back to false."})
        return attrs


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ["id", "email_enabled", "sms_enabled", "push_enabled", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        """
        Pre-checks the (gym, user) uniqueness constraint explicitly,
        same reasoning as TrainerSerializer/CertificationSerializer
        elsewhere in this project: `gym`/`user` are both server-
        injected (never client fields on this serializer), so relying
        on the model's own full_clean()-raised ValidationError at
        save() time would surface as an unhandled 500 rather than a
        clean 400 — DRF's exception handling does not automatically
        catch Django's core ValidationError.
        """
        request = self.context.get("request")
        if request is not None and self.instance is None:
            exists = NotificationPreference.objects.for_tenant(request.tenant).filter(user=request.user).exists()
            if exists:
                raise serializers.ValidationError("You already have notification preferences set at this gym.")
        return attrs
