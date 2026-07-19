from django.contrib import admin

from apps.classes.models import ClassSchedule, ClassSession, ClassType


@admin.register(ClassType)
class ClassTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "default_duration_minutes", "default_capacity", "is_active")
    list_filter = ("is_active", "gym")
    search_fields = ("name", "gym__name")
    ordering = ("gym", "name")


@admin.register(ClassSchedule)
class ClassScheduleAdmin(admin.ModelAdmin):
    list_display = ("class_type", "gym", "day_of_week", "start_time", "instructor", "capacity", "is_active")
    list_filter = ("day_of_week", "is_active", "gym")
    search_fields = ("class_type__name", "instructor__username", "instructor__email")
    autocomplete_fields = ("class_type", "instructor")
    ordering = ("gym", "day_of_week", "start_time")


@admin.register(ClassSession)
class ClassSessionAdmin(admin.ModelAdmin):
    list_display = ("class_type", "gym", "date", "start_time", "end_time", "instructor", "status", "capacity")
    list_filter = ("status", "gym", "date")
    search_fields = ("class_type__name", "instructor__username", "instructor__email", "location")
    autocomplete_fields = ("class_type", "schedule", "instructor")
    ordering = ("-date", "start_time")
    readonly_fields = ("id", "created_at", "updated_at")
