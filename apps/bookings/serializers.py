"""
Serializer for the Bookings API.

`gym` never appears in fields — always injected server-side from
`request.tenant` in the view's perform_create, per the project's
tenant-isolation convention.

Capacity enforcement is intentionally NOT done here — Booking's own
model docstring specifies it must happen in a service-layer
transaction (`SELECT ... FOR UPDATE` + count-and-create) to avoid a
race condition between concurrent requests for the last open slot.
That locking can only happen inside an open transaction in the view
(BookingViewSet.perform_create), not in serializer validation, which
runs before any transaction is guaranteed open. What IS validated
here — duplicate bookings and session bookability — has no such race:
both depend only on data that doesn't change between concurrent
requests for those specific checks (existing rows, the session's own
static schedule/status fields).
"""

from datetime import datetime

from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import GymMembership
from apps.bookings.models import Booking
from apps.classes.models import ClassSession
from apps.core.display import UserEmailField, UserNameField
from apps.memberships.models import Membership


class BookingSerializer(serializers.ModelSerializer):
    member_name = UserNameField("user")
    member_email = UserEmailField("user")
    class_name = serializers.CharField(source="session.class_type.name", read_only=True)
    session_date = serializers.DateField(source="session.date", read_only=True)
    session_start_time = serializers.TimeField(source="session.start_time", read_only=True)

    class Meta:
        model = Booking
        fields = [
            "id",
            "user",
            "member_name",
            "member_email",
            "session",
            "class_name",
            "session_date",
            "session_start_time",
            "membership",
            "status",
            "booked_at",
            "cancelled_at",
            "cancellation_reason",
            "created_at",
            "updated_at",
        ]
        # cancelled_at is never client-writable — it's always set
        # server-side (BookingViewSet) at the moment a booking's status
        # actually transitions to cancelled, the same convention `gym`
        # follows elsewhere in this project.
        read_only_fields = ["id", "booked_at", "cancelled_at", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        """
        Scopes `session` and `membership` to the current request's
        tenant, and `user` to gym members only — same fix, same reason
        as MembershipSerializer.plan / CheckInSerializer.booking:
        without this, a cross-tenant id would pass DRF's field
        validation and only be rejected by the model's own clean() via
        TenantScopedModel's automatic full_clean() on save(), producing
        an unhandled 500 instead of a clean 400.
        """
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["session"].queryset = ClassSession.objects.for_tenant(request.tenant)
            self.fields["membership"].queryset = Membership.objects.for_tenant(request.tenant)
            member_user_ids = GymMembership.objects.filter(gym=request.tenant, is_active=True).values_list(
                "user_id", flat=True
            )
            self.fields["user"].queryset = self.fields["user"].queryset.filter(id__in=member_user_ids)

    def validate_session(self, session):
        """
        Rejects sessions that are no longer bookable: cancelled,
        already completed, or already started. Only enforced on
        create (self.instance is None) — cancelling an existing
        booking must remain possible even after its session has
        started, so this check must not block updates.
        """
        if self.instance is not None:
            return session

        if session.status != ClassSession.Status.SCHEDULED:
            raise serializers.ValidationError("This class session is not open for booking.")

        session_start = timezone.make_aware(datetime.combine(session.date, session.start_time))
        if session_start <= timezone.now():
            raise serializers.ValidationError("This class session has already started or ended.")

        return session

    @staticmethod
    def _covering_membership(session, user):
        """
        Rule added 2026-11-28: people whose role at this gym is "member" may only
        be booked into a class when they hold an ACTIVE membership whose dates
        cover the class date (staff and trainers booking themselves are exempt).

        Returns the covering Membership, None when the rule does not apply
        (not a plain member), or False when it applies and no membership covers it.
        """
        is_member = GymMembership.objects.filter(
            gym=session.gym, user=user, is_active=True, role=GymMembership.Role.MEMBER
        ).exists()
        if not is_member:
            return None
        covering = (
            Membership.objects.for_tenant(session.gym)
            .filter(
                user=user,
                status=Membership.Status.ACTIVE,
                start_date__lte=session.date,
                end_date__gte=session.date,
            )
            .order_by("-end_date")
            .first()
        )
        return covering or False

    def validate(self, attrs):
        """
        Mirrors Booking.clean() at the DRF layer (cross-tenant session/
        membership, membership-user mismatch) so violations surface as
        clean 400s instead of reaching the model and raising Django's
        ValidationError as an unhandled 500 — same reasoning as
        CheckInSerializer.validate().

        Also pre-checks for a duplicate booking on create. This is a
        best-effort fast path, not the final safeguard — Booking's own
        UniqueConstraint(gym, user, session) remains the authoritative
        guarantee under concurrent requests. Note the constraint (and
        this check, to match it exactly) is NOT scoped to
        status=confirmed: a cancelled booking still occupies the
        (gym, user, session) triple, so re-booking the same session
        after cancelling is not currently supported by the model —
        this is existing, already-migrated model behavior, not
        something introduced here.
        """
        session = attrs.get("session", getattr(self.instance, "session", None))
        membership = attrs.get("membership", getattr(self.instance, "membership", None))
        user = attrs.get("user", getattr(self.instance, "user", None))

        errors = {}
        if membership is not None and user is not None and membership.user_id != user.id:
            errors["membership"] = "Membership must belong to the same user as this booking."

        if self.instance is None and session is not None and user is not None:
            if Booking.objects.for_tenant(session.gym).filter(user=user, session=session).exists():
                errors["session"] = "This user already has a booking for this session."
            elif "membership" not in errors:
                covering = self._covering_membership(session, user)
                if covering is False:
                    errors["membership"] = (
                        "An active membership covering the class date is needed to book. "
                        "Please renew the membership first."
                    )
                elif covering is not None and membership is None:
                    attrs["membership"] = covering  # record which membership the booking uses

        if errors:
            raise serializers.ValidationError(errors)
        return attrs
