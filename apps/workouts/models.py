"""
Workout plan/template and exercise library models.

Scope is deliberately limited to what Phase 1 named for this app:
"Workout plans/templates, exercise library" — NOT member-specific
workout logs/assignments (tracking what a member actually performed).
That's a distinct, more complex feature (performance history, weights
lifted over time) that belongs to a later phase once there's a
concrete requirement for it; adding it now would be speculative.

`workouts` depends on `tenants` and `trainers`, per Phase 1's
dependency table.

Design note: Exercise is tenant-scoped, not a shared global catalog.
Every other domain model in this schema is tenant-scoped (Gym is the
only exception, because it IS the tenant) — introducing a global,
cross-tenant reference table here would be a new architectural
pattern, not a reuse of an existing one, and raises real unanswered
questions (who curates it, is it visible across tenants, does that
violate "strict tenant isolation"). A gym re-adding "Push-up" to its
own library is acceptable, bounded duplication, not the kind of
duplication the project's "avoid duplicated data" rule is aimed at
(that rule targets redundant copies of the SAME fact within one
tenant, e.g. storing a computed total twice).
"""

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel, UUIDPrimaryKeyModel
from apps.trainers.models import Trainer


class Exercise(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A single exercise in a gym's library (e.g. "Barbell Squat").
    `is_active` retires an exercise without breaking historical
    WorkoutPlanExercise rows that reference it (PROTECT below).
    """

    class MuscleGroup(models.TextChoices):
        CHEST = "chest", "Chest"
        BACK = "back", "Back"
        LEGS = "legs", "Legs"
        SHOULDERS = "shoulders", "Shoulders"
        ARMS = "arms", "Arms"
        CORE = "core", "Core"
        FULL_BODY = "full_body", "Full Body"
        CARDIO = "cardio", "Cardio"

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    muscle_group = models.CharField(max_length=20, choices=MuscleGroup.choices, db_index=True)
    equipment_needed = models.CharField(
        max_length=255,
        blank=True,
        help_text="Free text, e.g. 'Barbell, Squat Rack'. Not normalized into a separate Equipment model — MVP scope.",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "exercise"
        verbose_name_plural = "exercises"
        constraints = [
            models.UniqueConstraint(fields=["gym", "name"], name="uniq_exercise_gym_name"),
        ]
        indexes = [
            models.Index(fields=["gym", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.gym.name})"


class WorkoutPlan(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A reusable workout template (e.g. "Beginner Strength Program"),
    authored by a Trainer. Not tied to any specific member — assigning
    a plan to a member is out of scope for this app (see module
    docstring).
    """

    class DifficultyLevel(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(Trainer, on_delete=models.PROTECT, related_name="workout_plans")
    difficulty_level = models.CharField(max_length=20, choices=DifficultyLevel.choices, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "workout plan"
        verbose_name_plural = "workout plans"
        constraints = [
            models.UniqueConstraint(fields=["gym", "name"], name="uniq_workoutplan_gym_name"),
        ]
        indexes = [
            models.Index(fields=["gym", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.gym.name})"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.created_by_id and self.gym_id and self.created_by.gym_id != self.gym_id:
            raise ValidationError({"created_by": "Trainer must belong to the same gym as this workout plan."})


class WorkoutPlanExercise(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    An ordered exercise entry within a WorkoutPlan, with its own
    prescription (sets/reps/rest). CASCADEs from WorkoutPlan (a
    plan's exercise list is subordinate detail data, same pattern as
    Certification/TrainerAvailability from Trainer) but PROTECTs the
    referenced Exercise (retire via is_active, don't delete history).

    No uniqueness constraint on (workout_plan, exercise): a plan can
    legitimately reference the same exercise twice (e.g. a warm-up
    set early and a heavy work set later at a different order
    position) — only the order position itself must be unique.
    """

    workout_plan = models.ForeignKey(WorkoutPlan, on_delete=models.CASCADE, related_name="exercises")
    exercise = models.ForeignKey(Exercise, on_delete=models.PROTECT, related_name="plan_entries")
    order = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    sets = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    reps = models.CharField(
        max_length=20,
        help_text="Free text to support real programming notation, e.g. '8-12', 'AMRAP', '30 sec'.",
    )
    rest_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Null means no prescribed rest (e.g. circuit-style) — a genuine, distinct state.",
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["workout_plan", "order"]
        verbose_name = "workout plan exercise"
        verbose_name_plural = "workout plan exercises"
        constraints = [
            models.UniqueConstraint(fields=["workout_plan", "order"], name="uniq_workoutplanexercise_plan_order"),
        ]
        indexes = [
            models.Index(fields=["gym", "workout_plan"]),
            models.Index(fields=["gym", "exercise"]),
        ]

    def __str__(self) -> str:
        return f"{self.workout_plan.name} #{self.order} — {self.exercise.name}"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.workout_plan_id and self.gym_id and self.workout_plan.gym_id != self.gym_id:
            errors["workout_plan"] = "Workout plan must belong to the same gym as this entry."
        if self.exercise_id and self.gym_id and self.exercise.gym_id != self.gym_id:
            errors["exercise"] = "Exercise must belong to the same gym as this entry."
        if errors:
            raise ValidationError(errors)
