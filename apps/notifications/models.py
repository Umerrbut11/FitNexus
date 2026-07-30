"""
Notifications app.

NotificationPreference was the only model until this milestone; two
others were deliberately deferred at the time, for reasons worth
keeping on record even though they no longer block implementation:

  - NotificationTemplate: still deferred. Its shape (placeholders,
    trigger events, HTML vs plain text) depends on real channel
    integrations (actual email/SMS/push providers) that don't exist
    in this codebase yet — building it now would still be locking in
    a schema shape before anything defines what it needs to hold.
  - Notification (a dispatch/event log, structurally similar to
    reports.GeneratedReport): the blocker was "it depends entirely on
    the not-yet-built automated dispatch service to ever be
    populated." This milestone IS that dispatch service's foundation
    — apps.notifications.services.create_notification() is the real,
    approved manual/programmatic entry pathway GeneratedReport already
    had and Notification previously lacked. The blocker is resolved,
    not overridden.

Notification and NotificationDelivery deliberately keep two separate
responsibilities apart, per the approved architecture: Notification is
the business event (what happened, why it matters, what to do next) —
recipient-facing content. NotificationDelivery is a delivery ATTEMPT
through one specific channel (in-app/email/sms/push/whatsapp) — one
row per (notification, channel) pair, its own independent status
lifecycle, and the only thing a future Celery worker needs to touch.
A Notification never needs to know how or whether it was delivered;
that responsibility lives entirely in NotificationDelivery.
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel, TenantScopedSoftDeleteModel, TimeStampedModel, UUIDPrimaryKeyModel


class NotificationPreference(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A single User's communication channel preferences at a specific
    Gym. Tenant-scoped (not platform-wide) — a user's trust in one
    gym's communications is independent of another's, consistent with
    every other per-gym relationship in this schema (Membership,
    Trainer, etc.).

    `user` uses CASCADE, not the PROTECT used everywhere else for User
    FKs — this is a deliberate deviation, not an inconsistency.
    Membership/Booking/Trainer are audit-significant business records
    that must never silently vanish; a preference row is a disposable
    settings toggle with no independent value once its User is gone.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    email_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=False, help_text="Defaults off — SMS carries real per-message cost and higher spam sensitivity than email.")
    push_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["user__username"]
        verbose_name = "notification preference"
        verbose_name_plural = "notification preferences"
        constraints = [
            models.UniqueConstraint(fields=["gym", "user"], name="uniq_notificationpreference_gym_user"),
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.gym.name} notification preferences"


class Notification(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel, TimeStampedModel):
    """
    A single business event addressed to a single recipient — the
    content itself, independent of whether or how it gets delivered
    (see the module docstring for why that's a separate model).

    One row per recipient, always — including broadcasts (per the
    approved architecture: a 500-member announcement is 500 rows via
    bulk_create(), not one shared row with a join table). This keeps
    read/dismiss state, timestamps, and history completely independent
    per user with no extra table, matching how every other per-user
    relationship in this schema already works (Membership, Booking,
    CheckIn) rather than introducing a new shared-parent pattern.

    `recipient` uses CASCADE, not the PROTECT used for audit-
    significant records elsewhere — same reasoning as
    NotificationPreference.user: a notification has no independent
    value once its recipient is gone.

    Soft-deleted (TenantScopedSoftDeleteModel) so "dismissed" and
    "deleted" can remain distinct concepts if a future milestone wants
    that distinction, and so a future retention/archival job has a
    natural, reversible cutoff to operate on rather than destructive
    deletes.

    `category` is denormalized from `event_type` (not derived on every
    read) specifically so a notification center can filter by category
    ("show me all booking notifications") with a plain indexed
    equality filter instead of deriving it in Python per row.
    Consistency between the two is guaranteed by construction: the
    only approved creation path is
    apps.notifications.services.create_notification(), which sets both
    from a single EVENT_CATEGORY_MAP — never set independently by a
    caller.
    """

    class Category(models.TextChoices):
        MEMBERSHIP = "membership", "Membership"
        BOOKING = "booking", "Booking"
        CLASS = "class", "Class"
        ATTENDANCE = "attendance", "Attendance"
        REPORT = "report", "Report"
        WORKOUT = "workout", "Workout"
        TRAINER = "trainer", "Trainer"
        SYSTEM = "system", "System"

    class EventType(models.TextChoices):
        MEMBERSHIP_EXPIRING = "membership_expiring", "Membership Expiring"
        MEMBERSHIP_EXPIRED = "membership_expired", "Membership Expired"
        PAYMENT_DUE = "payment_due", "Payment Due"
        PAYMENT_RECEIVED = "payment_received", "Payment Received"
        RENEWAL_COMPLETED = "renewal_completed", "Renewal Completed"
        BOOKING_CONFIRMED = "booking_confirmed", "Booking Confirmed"
        BOOKING_CANCELLED = "booking_cancelled", "Booking Cancelled"
        BOOKING_REMINDER = "booking_reminder", "Booking Reminder"
        WAITLIST_PROMOTED = "waitlist_promoted", "Waitlist Promoted"
        CLASS_CANCELLED = "class_cancelled", "Class Cancelled"
        CLASS_RESCHEDULED = "class_rescheduled", "Class Rescheduled"
        CLASS_FULL = "class_full", "Class Full"
        CAPACITY_ALMOST_FULL = "capacity_almost_full", "Capacity Almost Full"
        LOW_ATTENDANCE = "low_attendance", "Low Attendance"
        CONSECUTIVE_MISSED_SESSIONS = "consecutive_missed_sessions", "Consecutive Missed Sessions"
        REPORT_READY = "report_ready", "Report Ready"
        REPORT_FAILED = "report_failed", "Report Failed"
        WORKOUT_ASSIGNED = "workout_assigned", "Workout Assigned"
        WORKOUT_UPDATED = "workout_updated", "Workout Updated"
        TRAINER_NEW_CLIENT = "trainer_new_client", "New Client Assigned"
        TRAINER_SCHEDULE_UPDATED = "trainer_schedule_updated", "Schedule Updated"
        BILLING_REMINDER = "billing_reminder", "Billing Reminder"
        SUBSCRIPTION_RENEWAL = "subscription_renewal", "Subscription Renewal"
        TRIAL_ENDING = "trial_ending", "Trial Ending"
        GENERAL_ANNOUNCEMENT = "general_announcement", "General Announcement"
        MAINTENANCE = "maintenance", "Maintenance"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(max_length=20, choices=Category.choices, db_index=True)
    event_type = models.CharField(max_length=40, choices=EventType.choices, db_index=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)

    # "What happened / why it matters / what to do next" — the three
    # questions this whole feature exists to answer, per the approved
    # design brief.
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    action_url = models.CharField(max_length=500, blank=True)
    action_label = models.CharField(max_length=100, blank=True)

    # Structured per-event context (e.g. {"membership_id": "..."})
    # without forcing a nullable FK column for every one of the 25+
    # event types onto this table — a JSONField here is the extension
    # point future event types plug into without a migration.
    metadata = models.JSONField(default=dict, blank=True)

    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    is_dismissed = models.BooleanField(default=False)
    dismissed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        indexes = [
            models.Index(fields=["gym", "recipient", "is_read"]),
            models.Index(fields=["gym", "recipient", "-created_at"]),
            models.Index(fields=["gym", "category"]),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} -> {self.recipient} @ {self.gym.name}"


class NotificationDelivery(UUIDPrimaryKeyModel, TenantScopedSoftDeleteModel, TimeStampedModel):
    """
    One delivery ATTEMPT record for a single Notification through a
    single channel — never the notification's content itself (see
    Notification's docstring for the split rationale).

    At most one NotificationDelivery row per (notification, channel)
    pair, DB-enforced: a retry increments `attempt_count` and updates
    `status`/`last_attempted_at` on the SAME row, it does not create a
    second row for that channel. This keeps "what's the current
    delivery state for this notification's email attempt" a single,
    unambiguous row to query — exactly what a future Celery worker
    needs to pick up pending/failed-and-retryable work without any
    model or API redesign (per the approved Decision C).

    `channel` includes `in_app` deliberately, even though in-app
    delivery is really just "the Notification row existing and being
    queryable" — giving it its own NotificationDelivery row (created
    already `delivered`, immediately) keeps the delivery-status model
    uniform across every channel rather than special-casing one of
    them, which matters once a future notification-center UI wants to
    show delivery status per channel generically.

    `scheduled_at` supports reminder-style notifications (e.g. "Booking
    reminder" sent a fixed time before a session) without requiring any
    schema change once a scheduler exists to honor it — a future
    Celery Beat task simply queries
    `status=pending, scheduled_at__lte=now()`.
    """

    class Channel(models.TextChoices):
        IN_APP = "in_app", "In-App"
        EMAIL = "email", "Email"
        SMS = "sms", "SMS"
        PUSH = "push", "Push"
        WHATSAPP = "whatsapp", "WhatsApp"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        QUEUED = "queued", "Queued"
        SENDING = "sending", "Sending"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="deliveries")
    channel = models.CharField(max_length=10, choices=Channel.choices, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)

    attempt_count = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=3)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    last_attempted_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    provider_message_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="External provider's tracking id once a real channel integration exists (e.g. an email provider's message id). Unused until then.",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "notification delivery"
        verbose_name_plural = "notification deliveries"
        constraints = [
            models.UniqueConstraint(fields=["notification", "channel"], name="uniq_delivery_notification_channel"),
        ]
        indexes = [
            models.Index(fields=["gym", "status"]),
            models.Index(fields=["gym", "channel", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.notification_id} via {self.channel} [{self.status}]"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.notification_id and self.gym_id and self.notification.gym_id != self.gym_id:
            raise ValidationError({"notification": "Notification must belong to the same gym as this delivery."})
