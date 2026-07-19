from django.contrib import admin

from apps.memberships.models import Membership, MembershipPlan, Payment, PaymentMethod, Transaction


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "price", "currency", "billing_interval", "is_active")
    list_filter = ("billing_interval", "is_active", "gym")
    search_fields = ("name", "gym__name")
    ordering = ("gym", "name")


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "plan", "status", "start_date", "end_date", "auto_renew")
    list_filter = ("status", "auto_renew", "gym")
    search_fields = ("user__username", "user__email", "gym__name")
    ordering = ("-start_date",)


@admin.register(PaymentMethod)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = ("display_name", "gym", "method_type", "is_active")
    list_filter = ("method_type", "is_active", "gym")
    search_fields = ("display_name", "gym__name")
    ordering = ("gym", "display_name")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "membership", "gym", "amount_due", "currency", "status", "due_date")
    list_filter = ("status", "gym")
    search_fields = ("membership__user__username", "membership__user__email")
    ordering = ("-due_date",)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("id", "payment", "gym", "transaction_type", "amount", "currency", "status", "processed_at")
    list_filter = ("transaction_type", "status", "gym")
    search_fields = ("reference_number", "payment__membership__user__username")
    ordering = ("-created_at",)
