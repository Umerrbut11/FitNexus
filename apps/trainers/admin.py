from django.contrib import admin

from apps.trainers.models import Certification, Trainer, TrainerAvailability


class CertificationInline(admin.TabularInline):
    model = Certification
    extra = 0
    fields = ("name", "issuing_body", "credential_id", "issued_date", "expiry_date")


class TrainerAvailabilityInline(admin.TabularInline):
    model = TrainerAvailability
    extra = 0
    fields = ("day_of_week", "start_time", "end_time")


@admin.register(Trainer)
class TrainerAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "years_of_experience", "is_active")
    list_filter = ("is_active", "gym")
    search_fields = ("user__username", "user__email", "specialties")
    autocomplete_fields = ("user",)
    list_select_related = ("user", "gym")
    ordering = ("gym", "user__username")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [CertificationInline, TrainerAvailabilityInline]

    def save_formset(self, request, form, formset, change):
        """
        Certification/TrainerAvailability both require a non-nullable
        `gym` FK (every TenantScopedModel does), but `gym` is
        deliberately excluded from the inline form fields — it should
        never be independently selected, only ever match the parent
        Trainer's gym. Without this, saving an inline row would fail
        with a missing-required-field error.
        """
        instances = formset.save(commit=False)
        for instance in instances:
            instance.gym = form.instance.gym
            instance.save()
        formset.save_m2m()


@admin.register(Certification)
class CertificationAdmin(admin.ModelAdmin):
    list_display = ("name", "trainer", "gym", "issuing_body", "issued_date", "expiry_date")
    list_filter = ("gym",)
    search_fields = ("name", "issuing_body", "trainer__user__username")
    autocomplete_fields = ("trainer",)
    list_select_related = ("trainer", "trainer__user", "gym")
    ordering = ("-issued_date",)


@admin.register(TrainerAvailability)
class TrainerAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("trainer", "gym", "day_of_week", "start_time", "end_time")
    list_filter = ("day_of_week", "gym")
    search_fields = ("trainer__user__username",)
    autocomplete_fields = ("trainer",)
    list_select_related = ("trainer", "trainer__user", "gym")
    ordering = ("gym", "day_of_week", "start_time")
