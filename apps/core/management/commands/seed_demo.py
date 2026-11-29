"""
Fill a LOCAL database with a small demo gym so every web page has data.

    python manage.py seed_demo --password "<a strong password you choose>"

Creates one gym ("Demo Gym") with an owner, manager, front-desk, trainer and
five members, plans, memberships, payments (3 paid, 1 unpaid), classes,
bookings, check-ins and notifications. All demo users share the password you pass in (nothing is
hard-coded). Refuses to run unless DEBUG is on, so it can never touch a live
database. Safe to re-run: it stops if the demo gym already exists.

    python manage.py seed_demo --password "..." --history

--history also adds about six weeks of past check-ins and paid renewals, so the
dashboard charts (activity, busiest hours, most active members) have a shape.
"""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import GymMembership, User
from apps.attendance.models import CheckIn
from apps.bookings.models import Booking
from apps.classes.models import ClassSession, ClassType
from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod, Transaction
from apps.notifications.models import Notification
from apps.notifications.services import create_notification
from apps.payments.services import record_transaction
from apps.tenants.models import Gym
from apps.trainers.models import Trainer

SLUG = "demo-gym"


class Command(BaseCommand):
    help = "Create a demo gym with sample data (local development only)."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True, help="Password for every demo user.")
        parser.add_argument("--history", action="store_true", help="Also add ~6 weeks of past check-ins and payments.")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG=True (local development).")
        password = options["password"]
        try:
            validate_password(password)
        except ValidationError as exc:
            raise CommandError("Password too weak: " + " ".join(exc.messages)) from exc
        if Gym.objects.filter(slug=SLUG).exists():
            raise CommandError("The demo gym already exists; nothing to do.")

        gym = Gym.objects.create(
            name="Demo Gym", slug=SLUG, email="hello@demo-gym.pk", city="Multan", country="PK", timezone="Asia/Karachi"
        )

        def person(username, first, last, role):
            user = User.objects.create_user(
                username=f"demo_{username}", email=f"{username}@demo-gym.pk", password=password, first_name=first, last_name=last
            )
            GymMembership.objects.create(gym=gym, user=user, role=role)
            return user

        owner = person("owner", "Umer", "Butt", "owner")
        person("manager", "Sana", "Iqbal", "manager")
        desk = person("frontdesk", "Ali", "Raza", "front_desk")
        coach = person("trainer", "Hamza", "Khan", "trainer")
        members = [
            person(f"member{i}", first, last, "member")
            for i, (first, last) in enumerate(
                [("Ayesha", "Malik"), ("Bilal", "Ahmed"), ("Fatima", "Noor"), ("Usman", "Tariq"), ("Zara", "Shah")], 1
            )
        ]

        Trainer.objects.create(
            gym=gym, user=coach, bio="Strength and conditioning coach.", specialties="Strength, HIIT", years_of_experience=6
        )

        today = timezone.localdate()
        monthly = MembershipPlan.objects.create(
            gym=gym, name="Monthly", price=Decimal("5000"), currency="PKR", billing_interval="monthly", duration_days=30
        )
        quarterly = MembershipPlan.objects.create(
            gym=gym, name="Quarterly", price=Decimal("13500"), currency="PKR", billing_interval="quarterly", duration_days=90
        )
        memberships = []
        for i, member in enumerate(members):
            plan = monthly if i % 2 == 0 else quarterly
            start = today - timedelta(days=10 * i)
            status = "expired" if i == 4 else "active"
            memberships.append(
                Membership.objects.create(
                    gym=gym, user=member, plan=plan, status=status, start_date=start,
                    end_date=start + timedelta(days=plan.duration_days if i != 4 else 5),
                )
            )

        # Bills: three paid at the desk (count as revenue), one still unpaid.
        cash = PaymentMethod.objects.create(gym=gym, method_type="cash", display_name="Cash")
        PaymentMethod.objects.create(gym=gym, method_type="bank_transfer", display_name="Bank transfer")
        for membership in memberships[:4]:
            bill = Payment.objects.create(
                gym=gym, membership=membership, amount_due=membership.plan.price, currency="PKR",
                due_date=membership.start_date,
            )
            if membership is not memberships[3]:
                record_transaction(
                    gym=gym, payment=bill, payment_method=cash,
                    transaction_type=Transaction.TransactionType.CHARGE, amount=membership.plan.price,
                    notes="Paid at the front desk",
                )

        yoga = ClassType.objects.create(gym=gym, name="Morning Yoga", default_duration_minutes=60, default_capacity=12)
        hiit = ClassType.objects.create(gym=gym, name="HIIT Blast", default_duration_minutes=45, default_capacity=10)
        sessions = []
        for offset in range(-2, 5):
            day = today + timedelta(days=offset)
            sessions.append(ClassSession.objects.create(
                gym=gym, class_type=yoga, instructor=coach, date=day, start_time=time(7, 0), end_time=time(8, 0),
                capacity=12, location="Studio A", status="completed" if offset < 0 else "scheduled",
            ))
            sessions.append(ClassSession.objects.create(
                gym=gym, class_type=hiit, instructor=coach, date=day, start_time=time(18, 0), end_time=time(18, 45),
                capacity=10, location="Main floor", status="completed" if offset < 0 else "scheduled",
            ))

        for i, member in enumerate(members[:4]):
            for session in sessions[i: i + 4]:
                status = "attended" if session.date < today else "confirmed"
                booking = Booking.objects.create(
                    gym=gym, user=member, session=session, membership=memberships[i], status=status
                )
                if status == "attended":
                    CheckIn.objects.create(gym=gym, user=member, booking=booking, method="manual", checked_in_by=desk)

        if options.get("history"):
            self._add_history(gym, members, memberships, cash, desk, today)

        create_notification(gym, owner, "payment_received", "Payment received",
                            body="Ayesha Malik paid PKR 5,000 for the Monthly plan.")
        create_notification(gym, owner, "membership_expiring", "Membership expiring soon",
                            body="Zara Shah's membership has expired.", priority="high")
        create_notification(gym, members[0], "booking_confirmed", "Booking confirmed",
                            body="You are booked into Morning Yoga tomorrow at 7:00.")

        self.stdout.write(self.style.SUCCESS(
            f"Demo gym created. Gym ID: {gym.id}\n"
            f"Log in as owner@demo-gym.pk (or manager@, frontdesk@, trainer@, member1@ ... member5@demo-gym.pk) "
            f"with the password you chose, and enter the Gym ID on the login page."
        ))

    def _add_history(self, gym, members, memberships, cash, desk, today):
        """Past check-ins (busy mornings and evenings) and earlier paid renewals, back-dated."""
        rng = random.Random(2026)  # fixed seed: the same demo every time  # noqa: S311
        tz = ZoneInfo(gym.timezone)  # times are in the gym's own local time
        hours = [6, 7, 7, 8, 8, 9, 12, 13, 17, 18, 18, 19, 19, 20, 21]
        for days_ago in range(1, 43):
            day = today - timedelta(days=days_ago)
            visitors = rng.sample(members[:4], k=rng.randint(1, 4))
            for member in visitors:
                stamp = timezone.make_aware(datetime.combine(day, time(rng.choice(hours), rng.randint(0, 59))), tz)
                check_in = CheckIn.objects.create(gym=gym, user=member, method="manual", checked_in_by=desk)
                CheckIn.objects.filter(pk=check_in.pk).update(checked_in_at=stamp)

        for i, membership in enumerate(memberships[:4]):
            for months_back in (1, 2) if i % 2 == 0 else (3,):
                due = today - timedelta(days=30 * months_back - i * 3)
                bill = Payment.objects.create(
                    gym=gym, membership=membership, amount_due=membership.plan.price, currency="PKR", due_date=due,
                )
                txn = record_transaction(
                    gym=gym, payment=bill, payment_method=cash, transaction_type=Transaction.TransactionType.CHARGE,
                    amount=membership.plan.price, notes="Earlier renewal (demo history)",
                )
                paid_at = timezone.make_aware(datetime.combine(due, time(11, 30)), tz)
                Transaction.objects.filter(pk=getattr(txn, "pk", None)).update(processed_at=paid_at, created_at=paid_at)
                # Old payments should not show up as brand-new "payment received" alerts.
                Notification.objects.filter(gym=gym, metadata__payment_id=str(bill.id)).delete()
