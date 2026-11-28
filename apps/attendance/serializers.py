"""
Serializer for the Attendance API.

`gym` never appears in fields — always injected server-side from
`request.tenant` in the view's perform_create.
"""

from rest_framework import serializers

from apps.accounts.models import GymMembership
from apps.attendance.models import CheckIn
from apps.bookings.models import Booking
from apps.core.display import UserEmailField, UserNameField

# Staff who may be recorded as processing a manual check-in.
CHECK_IN_STAFF_ROLES = ("owner", "manager", "front_desk")


class CheckInSerializer(serializers.ModelSerializer):
    member_name = UserNameField("user")
    member_email = UserEmailField("user")
    checked_in_by_name = UserNameField("checked_in_by")

    class Meta:
        model = CheckIn
        fields = [
            "id",
            "user",
            "member_name",
            "member_email",
            "booking",
            "method",
            "checked_in_by",
            "checked_in_by_name",
            "notes",
            "checked_in_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "checked_in_at", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        """
        Scopes `booking` to the current request's tenant — same fix,
        same reason as ClassSessionSerializer.class_type /
        MembershipSerializer.plan: without this, a cross-tenant
        booking id would pass DRF's field validation and only be
        rejected by the model's own clean() via TenantScopedModel's
        automatic full_clean() on save(), producing an unhandled 500
        instead of a clean 400.
        """
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["booking"].queryset = Booking.objects.for_tenant(request.tenant)
            # Security review 2026-11-28: `user` and `checked_in_by` used to
            # accept any user id in the system (other gyms included).
            active = GymMembership.objects.filter(gym=request.tenant, is_active=True)
            self.fields["user"].queryset = self.fields["user"].queryset.filter(
                id__in=active.values_list("user_id", flat=True)
            )
            self.fields["checked_in_by"].queryset = self.fields["checked_in_by"].queryset.filter(
                id__in=active.filter(role__in=CHECK_IN_STAFF_ROLES).values_list("user_id", flat=True)
            )

    def validate(self, attrs):
        """
        Mirrors CheckIn.clean() at the DRF layer, so violations
        surface as clean 400s (rest_framework.exceptions.ValidationError)
        instead of reaching the model and raising Django's
        ValidationError, which would otherwise be an unhandled 500.
        """
        booking = attrs.get("booking", getattr(self.instance, "booking", None))
        user = attrs.get("user", getattr(self.instance, "user", None))
        method = attrs.get("method", getattr(self.instance, "method", CheckIn.Method.MANUAL))
        checked_in_by = attrs.get("checked_in_by", getattr(self.instance, "checked_in_by", None))

        errors = {}
        if booking is not None and user is not None and booking.user_id != user.id:
            errors["booking"] = "Booking must belong to the same user as this check-in."
        if method == CheckIn.Method.SELF_SERVICE and checked_in_by is not None:
            errors["checked_in_by"] = "Self-service check-ins must not have a staff member recorded."
        if method == CheckIn.Method.MANUAL and checked_in_by is None:
            errors["checked_in_by"] = "Manual check-ins must record which staff member processed them."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs