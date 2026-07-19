from django.contrib import admin

from apps.reports.models import GeneratedReport


@admin.register(GeneratedReport)
class GeneratedReportAdmin(admin.ModelAdmin):
    list_display = ("report_type", "gym", "requested_by", "status", "period_start", "period_end", "requested_at")
    list_filter = ("report_type", "status", "gym")
    search_fields = ("requested_by__username", "requested_by__email", "gym__name")
    autocomplete_fields = ("requested_by",)
    list_select_related = ("gym", "requested_by")
    ordering = ("-requested_at",)
    readonly_fields = ("id", "requested_at", "created_at", "updated_at")
