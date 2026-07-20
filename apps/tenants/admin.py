from django.contrib import admin

from apps.tenants.models import Gym, GymOrganization, TenantMembership


@admin.register(Gym)
class GymAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "business_type", "is_active", "created_at")
    list_filter = ("business_type", "is_active", "country")
    search_fields = ("name", "slug", "email")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("id", "created_at", "updated_at")
    ordering = ("name",)


@admin.register(GymOrganization)
class GymOrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "created_at", "updated_at")
    search_fields = ("name", "owner__email")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(TenantMembership)
class TenantMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "role", "joined_at")
    list_filter = ("role",)
    search_fields = ("user__email", "organization__name")
    readonly_fields = ("joined_at",)
