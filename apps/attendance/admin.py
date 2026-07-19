from django.contrib import admin

from apps.attendance.models import CheckIn


@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "booking", "method", "checked_in_by", "checked_in_at")
    list_filter = ("method", "gym")
    search_fields = ("user__username", "user__email", "booking__session__class_type__name")
    autocomplete_fields = ("user", "booking", "checked_in_by")
    list_select_related = ("user", "checked_in_by", "booking", "booking__session", "booking__session__class_type")
    ordering = ("-checked_in_at",)
    readonly_fields = ("id", "checked_in_at", "created_at", "updated_at")
