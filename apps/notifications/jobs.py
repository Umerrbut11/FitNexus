"""
Jobs that run on a schedule (Celery Beat) or by hand:

    python manage.py run_daily_jobs      # once a day (morning)
    python manage.py send_pending_emails # every few minutes

run_daily_jobs():
  1. memberships whose end date has passed  -> status "expired" + tell the member
  2. memberships ending in 7, 3 or 1 day(s) -> reminder to the member
  3. confirmed class bookings for tomorrow   -> reminder to the member
  4. unpaid bills past their due date       -> reminder to the member (once per bill)

Every reminder is created at most once (checked through the notification's
metadata), so running a job twice in a day never sends duplicates.
Reminders go in-app and by e-mail (unless the person switched e-mail off in
their notification preferences).

send_pending_emails(): sends e-mail deliveries that are waiting, with up to
`max_attempts` tries. SMS / push / WhatsApp have no provider yet and stay
pending.
"""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.memberships.models import Membership, Payment
from apps.notifications.models import Notification, NotificationDelivery
from apps.notifications.services import create_notification

CHANNELS = (NotificationDelivery.Channel.IN_APP, NotificationDelivery.Channel.EMAIL)
EXPIRY_REMINDER_DAYS = (7, 3, 1)


def _already_sent(user, event_type, **metadata) -> bool:
    lookup = {f"metadata__{k}": v for k, v in metadata.items()}
    return Notification.objects.filter(recipient=user, event_type=event_type, **lookup).exists()


def expire_memberships(today=None) -> int:
    today = today or timezone.localdate()
    count = 0
    overdue = Membership.objects.filter(status=Membership.Status.ACTIVE, end_date__lt=today).select_related("user", "plan", "gym")
    for membership in overdue:
        with transaction.atomic():
            membership.status = Membership.Status.EXPIRED
            membership.save(update_fields=["status", "updated_at"])
            if not _already_sent(membership.user, Notification.EventType.MEMBERSHIP_EXPIRED,
                                 membership_id=str(membership.id)):
                create_notification(
                    membership.gym, membership.user, Notification.EventType.MEMBERSHIP_EXPIRED,
                    "Your membership has ended",
                    body=f"Your {membership.plan.name} membership at {membership.gym.name} ended on "
                         f"{membership.end_date:%d %b %Y}. Renew at the front desk or on the Payments page.",
                    action_url="/app/payments/", action_label="Renew", priority=Notification.Priority.HIGH,
                    metadata={"membership_id": str(membership.id)}, channels=CHANNELS,
                )
        count += 1
    return count


def send_expiry_reminders(today=None) -> int:
    today = today or timezone.localdate()
    sent = 0
    for days in EXPIRY_REMINDER_DAYS:
        ending = Membership.objects.filter(
            status=Membership.Status.ACTIVE, end_date=today + timedelta(days=days)
        ).select_related("user", "plan", "gym")
        for membership in ending:
            if _already_sent(membership.user, Notification.EventType.MEMBERSHIP_EXPIRING,
                             membership_id=str(membership.id), days_left=days):
                continue
            create_notification(
                membership.gym, membership.user, Notification.EventType.MEMBERSHIP_EXPIRING,
                f"Your membership ends in {days} day{'s' if days != 1 else ''}",
                body=f"Your {membership.plan.name} membership at {membership.gym.name} ends on "
                     f"{membership.end_date:%d %b %Y}. Renew to keep booking classes.",
                action_url="/app/payments/", action_label="Renew",
                priority=Notification.Priority.HIGH if days == 1 else Notification.Priority.NORMAL,
                metadata={"membership_id": str(membership.id), "days_left": days}, channels=CHANNELS,
            )
            sent += 1
    return sent


def send_booking_reminders(today=None) -> int:
    today = today or timezone.localdate()
    sent = 0
    tomorrow = (
        Booking.objects.filter(status=Booking.Status.CONFIRMED, session__date=today + timedelta(days=1),
                               session__status="scheduled")
        .select_related("user", "gym", "session__class_type")
    )
    for booking in tomorrow:
        if _already_sent(booking.user, Notification.EventType.BOOKING_REMINDER, booking_id=str(booking.id)):
            continue
        session = booking.session
        create_notification(
            booking.gym, booking.user, Notification.EventType.BOOKING_REMINDER,
            f"Tomorrow: {session.class_type.name} at {session.start_time:%H:%M}",
            body=f"You're booked into {session.class_type.name} tomorrow at {session.start_time:%H:%M}"
                 f"{' in ' + session.location if session.location else ''}. Can't come? Cancel on the Bookings page "
                 f"so someone else can have your spot.",
            action_url="/app/bookings/", action_label="My bookings",
            metadata={"booking_id": str(booking.id)}, channels=CHANNELS,
        )
        sent += 1
    return sent


def send_overdue_payment_reminders(today=None) -> int:
    today = today or timezone.localdate()
    sent = 0
    overdue = (
        Payment.objects.filter(status__in=[Payment.Status.PENDING, Payment.Status.PARTIALLY_PAID], due_date__lt=today)
        .select_related("membership__user", "membership__plan", "gym")
    )
    for payment in overdue:
        user = payment.membership.user
        if _already_sent(user, Notification.EventType.PAYMENT_DUE, payment_id=str(payment.id)):
            continue
        create_notification(
            payment.gym, user, Notification.EventType.PAYMENT_DUE,
            "Payment overdue",
            body=f"Your {payment.membership.plan.name} bill of {payment.currency} {payment.amount_due} was due on "
                 f"{payment.due_date:%d %b %Y}. Pay at the front desk or on the Payments page.",
            action_url="/app/payments/", action_label="Pay now", priority=Notification.Priority.HIGH,
            metadata={"payment_id": str(payment.id)}, channels=CHANNELS,
        )
        sent += 1
    return sent


def run_daily_jobs(today=None) -> dict:
    return {
        "memberships_expired": expire_memberships(today),
        "expiry_reminders": send_expiry_reminders(today),
        "booking_reminders": send_booking_reminders(today),
        "overdue_payment_reminders": send_overdue_payment_reminders(today),
    }


def send_pending_emails(limit: int = 200) -> dict:
    now = timezone.now()
    result = {"sent": 0, "failed": 0}
    pending = (
        NotificationDelivery.objects.filter(
            channel=NotificationDelivery.Channel.EMAIL,
            status__in=[NotificationDelivery.Status.PENDING, NotificationDelivery.Status.QUEUED],
        )
        .select_related("notification__recipient", "notification__gym")
        .order_by("created_at")[:limit]
    )
    for delivery in pending:
        if delivery.scheduled_at and delivery.scheduled_at > now:
            continue
        note = delivery.notification
        delivery.attempt_count += 1
        delivery.last_attempted_at = now
        try:
            body = note.body
            if note.action_url:
                body += f"\n\n{note.action_label or 'Open'}: {settings.SITE_URL.rstrip('/')}{note.action_url}"
            send_mail(f"{note.gym.name}: {note.title}", body + "\n\n— FitNexus", settings.DEFAULT_FROM_EMAIL,
                      [note.recipient.email], fail_silently=False)
            delivery.status = NotificationDelivery.Status.DELIVERED
            delivery.delivered_at = now
            delivery.error_message = ""
            result["sent"] += 1
        except Exception as exc:  # noqa: BLE001 - any mail error is recorded, never crashes the job
            delivery.error_message = str(exc)[:500]
            if delivery.attempt_count >= delivery.max_attempts:
                delivery.status = NotificationDelivery.Status.FAILED
            result["failed"] += 1
        delivery.save(update_fields=["attempt_count", "last_attempted_at", "status", "delivered_at",
                                     "error_message", "updated_at"])
    return result
