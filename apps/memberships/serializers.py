"""
Serializers for the Memberships API.

Scope: MembershipPlan and Membership only. PaymentMethod, Payment,
and Transaction are billing-detail resources, deliberately left for a
dedicated future "Billing API" milestone rather than bundled here
just because they share an app.

`gym` never appears in either serializer's fields — it is never
client-writable. It's always injected server-side from
`request.tenant` in the view's perform_create, per the project's
tenant-isolation convention.
"""

from rest_framework import serializers

from apps.core.display import UserEmailField, UserNameField
from apps.memberships.models import Membership, MembershipPlan


class MembershipPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = MembershipPlan
        fields = [
            "id",
            "name",
            "description",
            "price",
            "currency",
            "billing_interval",
            "duration_days",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class MembershipSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    member_name = UserNameField("user")
    member_email = UserEmailField("user")

    class Meta:
        model = Membership
        fields = [
            "id",
            "user",
            "member_name",
            "member_email",
            "plan",
            "plan_name",
            "status",
            "start_date",
            "end_date",
            "auto_renew",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "plan_name",
            "created_at",
            "updated_at",
        ]

    def __init__(self, *args, **kwargs):
        """
        Scopes the `plan` field's queryset to the current request's
        tenant. Without this, a client could submit another gym's
        MembershipPlan id: DRF's default field validation would
        accept it (the object exists, just in a different tenant),
        and the cross-tenant rejection would only happen when the
        model's own clean() runs via TenantScopedModel's automatic
        full_clean() on save(). That raises Django's
        core.exceptions.ValidationError — a type DRF's default
        exception handler does NOT translate into a 400 (only
        rest_framework.exceptions.ValidationError is handled),
        producing an unhandled 500 instead of a clean, expected 400.
        Scoping the queryset here stops an invalid id at DRF's own
        field-validation layer, before it can ever reach the model.
        """
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["plan"].queryset = MembershipPlan.objects.for_tenant(
                request.tenant
            )
            # Security review 2026-11-28: `user` used to accept any user id
            # in the system, so staff could attach (and then read the email
            # of) a user from another gym. Only this gym's active members now.
            from apps.accounts.models import GymMembership

            member_ids = GymMembership.objects.filter(gym=request.tenant, is_active=True).values_list(
                "user_id", flat=True
            )
            self.fields["user"].queryset = self.fields["user"].queryset.filter(id__in=member_ids)