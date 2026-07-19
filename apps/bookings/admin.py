from django.contrib import admin

from apps.bookings.models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("user", "session", "gym", "membership", "status", "booked_at")
    list_filter = ("status", "gym")
    search_fields = ("user__username", "user__email", "session__class_type__name")
    autocomplete_fields = ("user", "session", "membership")
    list_select_related = ("user", "session", "session__class_type", "membership")
    ordering = ("-booked_at",)
    readonly_fields = ("id", "booked_at", "created_at", "updated_at")
