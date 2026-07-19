from django.contrib import admin

from apps.notifications.models import NotificationPreference


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "email_enabled", "sms_enabled", "push_enabled")
    list_filter = ("email_enabled", "sms_enabled", "push_enabled", "gym")
    search_fields = ("user__username", "user__email", "gym__name")
    autocomplete_fields = ("user",)
    list_select_related = ("user", "gym")
    ordering = ("gym", "user__username")
