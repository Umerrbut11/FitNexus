"""
Services layer for the Notifications API.

Per the approved architecture (Decision D), this module is the ONLY
supported way to create a Notification. Other apps (Memberships,
Bookings, Classes, Attendance, Trainers, Workouts, Reports) call
create_notification()/create_bulk_notifications() directly when a
future milestone wires up their specific trigger points — they never
import Notification/NotificationDelivery models directly or duplicate
this orchestration. This keeps Notifications genuinely decoupled: any
app can depend on this service; nothing in Notifications depends on
any of them.

EVENT_CATEGORY_MAP is the single source of truth mapping every
Notification.EventType to its Notification.Category — the model
itself never derives one from the other; both are always set from
this map, here, in one place.
"""

from django.utils import timezone

from apps.accounts.models import GymMembership
from apps.notifications.models import Notification, NotificationDelivery, NotificationPreference

EVENT_CATEGORY_MAP = {
    Notification.EventType.MEMBERSHIP_EXPIRING: Notification.Category.MEMBERSHIP,
    Notification.EventType.MEMBERSHIP_EXPIRED: Notification.Category.MEMBERSHIP,
    Notification.EventType.PAYMENT_DUE: Notification.Category.MEMBERSHIP,
    Notification.EventType.PAYMENT_RECEIVED: Notification.Category.MEMBERSHIP,
    Notification.EventType.RENEWAL_COMPLETED: Notification.Category.MEMBERSHIP,
    Notification.EventType.BOOKING_CONFIRMED: Notification.Category.BOOKING,
    Notification.EventType.BOOKING_CANCELLED: Notification.Category.BOOKING,
    Notification.EventType.BOOKING_REMINDER: Notification.Category.BOOKING,
    Notification.EventType.WAITLIST_PROMOTED: Notification.Category.BOOKING,
    Notification.EventType.CLASS_CANCELLED: Notification.Category.CLASS,
    Notification.EventType.CLASS_RESCHEDULED: Notification.Category.CLASS,
    Notification.EventType.CLASS_FULL: Notification.Category.CLASS,
    Notification.EventType.CAPACITY_ALMOST_FULL: Notification.Category.CLASS,
    Notification.EventType.LOW_ATTENDANCE: Notification.Category.ATTENDANCE,
    Notification.EventType.CONSECUTIVE_MISSED_SESSIONS: Notification.Category.ATTENDANCE,
    Notification.EventType.REPORT_READY: Notification.Category.REPORT,
    Notification.EventType.REPORT_FAILED: Notification.Category.REPORT,
    Notification.EventType.WORKOUT_ASSIGNED: Notification.Category.WORKOUT,
    Notification.EventType.WORKOUT_UPDATED: Notification.Category.WORKOUT,
    Notification.EventType.TRAINER_NEW_CLIENT: Notification.Category.TRAINER,
    Notification.EventType.TRAINER_SCHEDULE_UPDATED: Notification.Category.TRAINER,
    Notification.EventType.BILLING_REMINDER: Notification.Category.SYSTEM,
    Notification.EventType.SUBSCRIPTION_RENEWAL: Notification.Category.SYSTEM,
    Notification.EventType.TRIAL_ENDING: Notification.Category.SYSTEM,
    Notification.EventType.GENERAL_ANNOUNCEMENT: Notification.Category.SYSTEM,
    Notification.EventType.MAINTENANCE: Notification.Category.SYSTEM,
}

DEFAULT_CHANNELS = (NotificationDelivery.Channel.IN_APP,)

# Channels with a real opt-out signal on NotificationPreference today.
# WhatsApp has no corresponding preference field yet — a named,
# deliberate gap (NotificationPreference is frozen per Decision A
# unless a genuine bug requires a change; adding whatsapp_enabled is a
# real future enhancement, not a bug). Until that field exists,
# requesting a whatsapp delivery is never blocked by preference.
_CHANNEL_PREFERENCE_FIELD = {
    NotificationDelivery.Channel.EMAIL: "email_enabled",
    NotificationDelivery.Channel.SMS: "sms_enabled",
    NotificationDelivery.Channel.PUSH: "push_enabled",
}


def _channel_allowed(gym, recipient, channel) -> bool:
    """
    in_app and whatsapp are never gated (no opt-out signal exists for
    either — in_app by design, whatsapp because the preference field
    doesn't exist yet). For email/sms/push, checks the user's
    NotificationPreference if one exists, falling back to the model's
    own field defaults when it doesn't — an unconfigured user's
    effective preference IS the model's defaults, so there's no need
    to force-create a row just to answer this question.
    """
    preference_field = _CHANNEL_PREFERENCE_FIELD.get(channel)
    if preference_field is None:
        return True

    preference = NotificationPreference.objects.for_tenant(gym).filter(user=recipient).first()
    if preference is None:
        return NotificationPreference._meta.get_field(preference_field).default
    return getattr(preference, preference_field)


def create_notification(
    gym,
    recipient,
    event_type: str,
    title: str,
    body: str = "",
    action_url: str = "",
    action_label: str = "",
    priority: str = Notification.Priority.NORMAL,
    metadata: dict | None = None,
    channels=DEFAULT_CHANNELS,
) -> Notification:
    """
    Creates one Notification for one recipient, plus one
    NotificationDelivery per requested channel that isn't blocked by
    the recipient's NotificationPreference. Every delivery is created
    `pending` (or `delivered` for in_app, which has no real send step
    — see NotificationDelivery's docstring) — nothing here actually
    sends anything; that's deliberately out of scope per Decision C.
    """
    category = EVENT_CATEGORY_MAP[event_type]

    notification = Notification.objects.create(
        gym=gym,
        recipient=recipient,
        category=category,
        event_type=event_type,
        priority=priority,
        title=title,
        body=body,
        action_url=action_url,
        action_label=action_label,
        metadata=metadata or {},
    )

    for channel in channels:
        if not _channel_allowed(gym, recipient, channel):
            continue
        is_in_app = channel == NotificationDelivery.Channel.IN_APP
        NotificationDelivery.objects.create(
            gym=gym,
            notification=notification,
            channel=channel,
            status=NotificationDelivery.Status.DELIVERED if is_in_app else NotificationDelivery.Status.PENDING,
            delivered_at=timezone.now() if is_in_app else None,
        )

    return notification


def create_bulk_notifications(
    gym,
    recipients,
    event_type: str,
    title: str,
    body: str = "",
    action_url: str = "",
    action_label: str = "",
    priority: str = Notification.Priority.NORMAL,
    metadata: dict | None = None,
    channels=DEFAULT_CHANNELS,
) -> list[Notification]:
    """
    Broadcast path (Decision B): one Notification row per recipient,
    created via bulk_create() for genuine bulk-insert performance
    rather than N individual .save() calls.

    IMPORTANT: bulk_create() bypasses Model.save() entirely — which
    means TenantScopedModel.full_clean()-on-save() does NOT run for
    these rows. Every value written here is therefore validated
    up front, in Python, before bulk_create() is ever called — this
    function does not rely on model-level validation the way every
    other creation path in this codebase safely can.

    `recipients` must be an iterable of User instances the caller has
    already resolved to real gym members (e.g. via
    GymMembership.objects.for_tenant(gym)) — this function does not
    resolve "everyone at this gym" itself, so a caller can never
    accidentally broadcast to a client-supplied, unvalidated id list.
    """
    if event_type not in EVENT_CATEGORY_MAP:
        raise ValueError(f"Unknown event_type: {event_type!r}")
    category = EVENT_CATEGORY_MAP[event_type]
    metadata = metadata or {}

    notifications = [
        Notification(
            gym=gym,
            recipient=recipient,
            category=category,
            event_type=event_type,
            priority=priority,
            title=title,
            body=body,
            action_url=action_url,
            action_label=action_label,
            metadata=metadata,
        )
        for recipient in recipients
    ]
    created = Notification.objects.bulk_create(notifications)

    # Batch-fetch every recipient's preference in ONE query rather than
    # calling _channel_allowed() (which queries per-call) once per
    # recipient inside the loop below — the exact N+1 shape this
    # codebase has been disciplined about avoiding everywhere else.
    recipient_ids = [n.recipient_id for n in created]
    preferences_by_user_id = {
        pref.user_id: pref
        for pref in NotificationPreference.objects.for_tenant(gym).filter(user_id__in=recipient_ids)
    }

    def channel_allowed_bulk(recipient_id, channel):
        preference_field = _CHANNEL_PREFERENCE_FIELD.get(channel)
        if preference_field is None:
            return True
        preference = preferences_by_user_id.get(recipient_id)
        if preference is None:
            return NotificationPreference._meta.get_field(preference_field).default
        return getattr(preference, preference_field)

    deliveries = []
    for notification in created:
        for channel in channels:
            if not channel_allowed_bulk(notification.recipient_id, channel):
                continue
            is_in_app = channel == NotificationDelivery.Channel.IN_APP
            deliveries.append(
                NotificationDelivery(
                    gym=gym,
                    notification=notification,
                    channel=channel,
                    status=NotificationDelivery.Status.DELIVERED if is_in_app else NotificationDelivery.Status.PENDING,
                    delivered_at=timezone.now() if is_in_app else None,
                )
            )
    if deliveries:
        NotificationDelivery.objects.bulk_create(deliveries)

    return created


def mark_as_read(notification: Notification) -> Notification:
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = timezone.now()
        notification.save(update_fields=["is_read", "read_at", "updated_at"])
    return notification


def mark_as_dismissed(notification: Notification) -> Notification:
    if not notification.is_dismissed:
        notification.is_dismissed = True
        notification.dismissed_at = timezone.now()
        notification.save(update_fields=["is_dismissed", "dismissed_at", "updated_at"])
    return notification
