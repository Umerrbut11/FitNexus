from django.contrib import admin

from apps.core.models import ErrorEvent


@admin.register(ErrorEvent)
class ErrorEventAdmin(admin.ModelAdmin):
    """Read-only: crashes counted by apps/core/error_log.py (errors without a gym are only here)."""

    list_display = ("error_type", "route", "location", "count", "gym", "last_seen", "last_request_id")
    list_filter = ("source",)
    ordering = ("-last_seen",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
