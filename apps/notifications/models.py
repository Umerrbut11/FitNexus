"""
Notifications app — one model: NotificationPreference.

Two other candidate models were deliberately rejected, not overlooked:

  - NotificationTemplate: its shape (placeholders, trigger events,
    HTML vs plain text) depends on a dispatch mechanism that doesn't
    exist yet (Phase 17). Building it now risks locking in a schema
    shape before anything defines what it actually needs to hold —
    the same "dead schema ahead of its mechanism" problem already
    reasoned through when `analytics` was given zero models.
  - Notification (a dispatch/send log, structurally similar to
    reports.GeneratedReport): rejected specifically because, unlike
    GeneratedReport, it has no sensible manual-entry pathway. A staff
    member can meaningfully click "generate this report" through the
    admin today; nobody manually fabricates "an SMS was sent" log
    rows. It depends entirely on the not-yet-built automated dispatch
    service to ever be populated.

NotificationPreference is different: a user's opt-in/opt-out per
channel is genuinely not derivable from any existing app, and has
real present-day value independent of any dispatch mechanism — it's
consent data worth capturing before the feature ships.
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel, UUIDPrimaryKeyModel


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
