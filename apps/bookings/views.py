"""
View for the Bookings API.

Queryset scoped via `.objects.for_tenant(request.tenant)`. `gym` is
injected server-side from `request.tenant` in perform_create, never
client-writable — same convention as every other app in this project.

Permission model (Option A, per the approved plan):
  - Owner/Manager/FrontDesk may view and manage every booking at the
    gym (front-desk-assisted booking, same reasoning as
    MembershipViewSet).
  - A Member may create bookings for themselves, view only their own
    bookings, and cancel (status -> cancelled) only their own bookings
    — they may not modify any other booking field, and may not act on
    another member's booking at all.
  - DELETE (hard removal from the ledger via soft-delete) is
    staff-only. Cancellation is a status transition, not a deletion —
    these are deliberately different operations in this domain, so a
    member's self-service access does not extend to destroy().
"""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.bookings.models import Booking
from apps.bookings.serializers import BookingSerializer
from apps.classes.models import ClassSession
from apps.core.permissions import IsTenantScoped

STAFF_ROLES = ("owner", "manager", "front_desk")


class BookingViewSet(viewsets.ModelViewSet):
    serializer_class = BookingSerializer

    def get_queryset(self):
        queryset = Booking.objects.for_tenant(self.request.tenant).select_related("user", "session__class_type")
        if HasGymRole(*STAFF_ROLES)().has_permission(self.request, self):
            return queryset
        if HasGymRole("trainer")().has_permission(self.request, self):
            # Added 2026-11-28: trainers also see who is booked into the classes
            # THEY teach (read-only: changing someone else's booking is still
            # refused by the object permission, which needs staff or the owner).
            return queryset.filter(Q(user=self.request.user) | Q(session__instructor=self.request.user))
        return queryset.filter(user=self.request.user)

    def get_permissions(self):
        # get_permissions() replaces DEFAULT_PERMISSION_CLASSES entirely
        # — IsAuthenticated must be explicit in every branch.
        if self.action in ("list", "retrieve"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole(*STAFF_ROLES) | IsResourceOwner())(),
            ]
        if self.action == "create":
            # Any active gym membership (any role) may create a booking —
            # this is the one write action a plain Member is allowed to
            # initiate at all, matching the milestone's self-booking
            # requirement.
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*STAFF_ROLES, "trainer", "member")()]
        if self.action in ("update", "partial_update"):
            return [
                IsAuthenticated(),
                IsTenantScoped(),
                (HasGymRole(*STAFF_ROLES) | IsResourceOwner())(),
            ]
        # destroy, and any other action: staff-only.
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*STAFF_ROLES)()]

    def perform_create(self, serializer):
        """
        Enforces two rules that can't live in the serializer:

        1. A non-staff user may only create a booking for themselves
           — object-level ownership doesn't exist yet at create time,
           so this can't be expressed via IsResourceOwner.
        2. Capacity is enforced here, inside an atomic transaction with
           select_for_update() locking the target session row, exactly
           as prescribed by Booking's own model docstring. This is the
           one part of booking validation with a genuine race
           condition — two concurrent requests for the last open slot
           must not both succeed — so it cannot be a serializer-level
           count check, which runs outside any guaranteed transaction.
        """
        requested_user = serializer.validated_data.get("user") or self.request.user
        is_staff = HasGymRole(*STAFF_ROLES)().has_permission(self.request, self)
        if requested_user.id != self.request.user.id and not is_staff:
            self.permission_denied(self.request, message="You may only create bookings for yourself.")

        session = serializer.validated_data["session"]

        with transaction.atomic():
            locked_session = ClassSession.objects.select_for_update().get(pk=session.pk)
            confirmed_count = (
                Booking.objects.for_tenant(self.request.tenant)
                .filter(session=locked_session, status=Booking.Status.CONFIRMED)
                .count()
            )
            if confirmed_count >= locked_session.capacity:
                raise ValidationError({"session": "This class session is fully booked."})
            serializer.save(gym=self.request.tenant, user=requested_user)

    def perform_update(self, serializer):
        """
        Staff may update any field on any booking. A non-staff user
        (permitted to reach this point only for their own booking, via
        IsResourceOwner) may ONLY transition status to cancelled, plus
        optionally set cancellation_reason — any other field change is
        denied. cancelled_at is always server-computed, for both staff
        and members, the moment status actually transitions to
        cancelled — never client-writable, matching how `gym` is
        handled project-wide.
        """
        instance = serializer.instance
        is_staff = HasGymRole(*STAFF_ROLES)().has_permission(self.request, self)

        if not is_staff:
            allowed_fields = {"status", "cancellation_reason"}
            changed_fields = set(serializer.validated_data.keys())
            if changed_fields - allowed_fields:
                self.permission_denied(
                    self.request, message="Members may only cancel their own bookings, not modify other fields."
                )
            new_status = serializer.validated_data.get("status", instance.status)
            if new_status != Booking.Status.CANCELLED:
                self.permission_denied(self.request, message="Members may only cancel bookings.")

        new_status = serializer.validated_data.get("status", instance.status)
        if new_status == Booking.Status.CANCELLED and instance.status != Booking.Status.CANCELLED:
            serializer.save(cancelled_at=timezone.now())
        else:
            serializer.save()
