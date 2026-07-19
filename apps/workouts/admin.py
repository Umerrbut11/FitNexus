from django.contrib import admin

from apps.workouts.models import Exercise, WorkoutPlan, WorkoutPlanExercise


class WorkoutPlanExerciseInline(admin.TabularInline):
    model = WorkoutPlanExercise
    extra = 0
    fields = ("order", "exercise", "sets", "reps", "rest_seconds", "notes")
    autocomplete_fields = ("exercise",)
    ordering = ("order",)


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "muscle_group", "equipment_needed", "is_active")
    list_filter = ("muscle_group", "is_active", "gym")
    search_fields = ("name", "gym__name")
    list_select_related = ("gym",)
    ordering = ("gym", "name")


@admin.register(WorkoutPlan)
class WorkoutPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "created_by", "difficulty_level", "is_active")
    list_filter = ("difficulty_level", "is_active", "gym")
    search_fields = ("name", "created_by__user__username", "gym__name")
    autocomplete_fields = ("created_by",)
    list_select_related = ("gym", "created_by", "created_by__user")
    ordering = ("gym", "name")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [WorkoutPlanExerciseInline]

    def save_formset(self, request, form, formset, change):
        """
        WorkoutPlanExercise requires a non-nullable `gym` FK, deliberately
        excluded from the inline form (must always match the parent
        WorkoutPlan's gym) — same fix already applied to TrainerAdmin's
        inlines, reused here rather than reinvented.
        """
        instances = formset.save(commit=False)
        for instance in instances:
            instance.gym = form.instance.gym
            instance.save()
        formset.save_m2m()


@admin.register(WorkoutPlanExercise)
class WorkoutPlanExerciseAdmin(admin.ModelAdmin):
    list_display = ("workout_plan", "order", "exercise", "sets", "reps", "gym")
    list_filter = ("gym",)
    search_fields = ("workout_plan__name", "exercise__name")
    autocomplete_fields = ("workout_plan", "exercise")
    list_select_related = ("workout_plan", "exercise", "gym")
    ordering = ("workout_plan", "order")
