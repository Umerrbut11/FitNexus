from django.contrib import admin

from apps.tenants.models import Gym


@admin.register(Gym)
class GymAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "business_type", "is_active", "created_at")
    list_filter = ("business_type", "is_active", "country")
    search_fields = ("name", "slug", "email")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("id", "created_at", "updated_at")
    ordering = ("name",)
