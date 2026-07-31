"""
Services layer for the Payments API.

Per the approved architecture, this module is the ONE place
Payment.status is ever computed. No serializer, view, or admin action
sets Payment.status directly — every path that could change it
(recording a transaction, voiding one) goes through
recalculate_payment_status() here, so the logic exists in exactly one
place and is reused everywhere, per Decision (d).

Status derivation is deliberately based only on COMPLETED
transactions (matching Transaction's own docstring: it's "a single,
immutable monetary event" — a pending or failed transaction hasn't
happened yet, financially speaking):

  net_paid = sum(completed charges) - sum(completed refunds)

  - charged > 0 and net_paid <= 0  -> REFUNDED  (something was
    charged and has since been fully refunded)
  - net_paid <= 0                  -> PENDING   (nothing paid yet)
  - 0 < net_paid < amount_due      -> PARTIALLY_PAID
  - net_paid >= amount_due         -> PAID

Payment.Status.FAILED is deliberately NOT a reachable state from this
recalculation. A failed Transaction doesn't make the Payment itself
"failed" — it just means that attempt didn't count; the Payment
remains PENDING (or whatever completed transactions otherwise put it
at) until something completes. FAILED remains available as a status
value for administrative/record-keeping use outside this automatic
path, but this service never sets it — recalculate_payment_status()
only ever produces one of the four derived states above.

FUTURE RECOMMENDATION (not implemented — no model/migration change
was made for this milestone per Decision b): Transaction.reference_number
has no uniqueness constraint today, so two staff members could record
the same bank slip/reference twice with nothing preventing it. Adding
UniqueConstraint(gym, reference_number) where non-blank would close
this real audit-integrity gap. Recorded here for a future milestone,
not acted on now.
"""

from decimal import Decimal

from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.memberships.models import Payment, Transaction
from apps.notifications.models import Notification
from apps.notifications.services import create_notification


def recalculate_payment_status(payment: Payment) -> Payment:
    """
    Recomputes and persists `payment.status` from its completed
    Transaction rows. Idempotent — calling it repeatedly with no
    intervening Transaction changes is a no-op (no extra save, no
    duplicate notification).

    Fires a PAYMENT_RECEIVED notification (already-approved,
    already-wired EventType — see apps.notifications.services) the
    moment a payment newly reaches PAID, and only then: not on every
    recalculation, and not for PARTIALLY_PAID/REFUNDED/PENDING
    transitions, which is a deliberately narrow, unambiguous trigger
    matching exactly what's pre-wired rather than inventing broader
    notification behavior this milestone wasn't asked to build.
    """
    totals = payment.transactions.filter(status=Transaction.Status.COMPLETED).aggregate(
        charged=Sum("amount", filter=Q(transaction_type=Transaction.TransactionType.CHARGE)),
        refunded=Sum("amount", filter=Q(transaction_type=Transaction.TransactionType.REFUND)),
    )
    charged = totals["charged"] or Decimal("0")
    refunded = totals["refunded"] or Decimal("0")
    net_paid = charged - refunded

    if charged > 0 and net_paid <= 0:
        new_status = Payment.Status.REFUNDED
    elif net_paid <= 0:
        new_status = Payment.Status.PENDING
    elif net_paid < payment.amount_due:
        new_status = Payment.Status.PARTIALLY_PAID
    else:
        new_status = Payment.Status.PAID

    if payment.status != new_status:
        newly_paid = new_status == Payment.Status.PAID
        payment.status = new_status
        payment.save(update_fields=["status", "updated_at"])
        if newly_paid:
            create_notification(
                payment.gym,
                payment.membership.user,
                Notification.EventType.PAYMENT_RECEIVED,
                "Payment received",
                body=f"Your payment of {payment.amount_due} {payment.currency} has been received in full.",
                metadata={"payment_id": str(payment.id)},
            )

    return payment


def record_transaction(
    *,
    gym,
    payment: Payment,
    payment_method,
    transaction_type: str,
    amount,
    currency: str | None = None,
    reference_number: str = "",
    notes: str = "",
    status: str = Transaction.Status.COMPLETED,
) -> Transaction:
    """
    The sole supported way to create a Transaction. Creates the row,
    then immediately calls recalculate_payment_status() on its parent
    Payment — this is what makes "Payment.status is always correct"
    an invariant rather than something callers have to remember to
    maintain themselves.

    Wrapped in a single atomic block so a Transaction is never left
    committed with its Payment's status out of sync (e.g. on a crash
    between the two writes) — both succeed or neither does.
    """
    with db_transaction.atomic():
        txn = Transaction.objects.create(
            gym=gym,
            payment=payment,
            payment_method=payment_method,
            transaction_type=transaction_type,
            status=status,
            amount=amount,
            currency=currency or payment.currency,
            reference_number=reference_number,
            notes=notes,
            processed_at=timezone.now() if status == Transaction.Status.COMPLETED else None,
        )
        recalculate_payment_status(payment)
    return txn
