"""
Serializers for the Workouts API.

`gym` never appears in fields — injected server-side from
`request.tenant` in each view's perform_create, per project convention.

Neither `Exercise` nor `WorkoutPlan` declares `unique_together` (they
use `constraints = [models.UniqueConstraint(...)]` instead) — and
because both of those constraints include `gym`, which is never a
serializer field, DRF's ModelSerializer cannot auto-detect them into a
validator (auto-detection requires every field in the constraint to
be present on the serializer). Both are re-checked explicitly below to
surface a clean 400 instead of an unhandled IntegrityError 500, same
reasoning as Certification/TrainerAvailability's duplicate checks.

WorkoutPlanExercise's `(workout_plan, order)` constraint is different:
neither field is `gym`, both ARE serializer fields, so DRF's
ModelSerializer *does* auto-detect it and attaches its own
UniqueTogetherValidator automatically (confirmed against the
project's installed DRF 3.16) — no manual duplicate-order check is
needed or included here.
"""

from rest_framework import serializers

from apps.trainers.models import Trainer
from apps.workouts.models import Exercise, WorkoutPlan, WorkoutPlanExercise


class ExerciseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exercise
        fields = [
            "id",
            "name",
            "description",
            "muscle_group",
            "equipment_needed",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, name):
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            queryset = Exercise.objects.for_tenant(request.tenant).filter(name=name)
            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError("An exercise with this name already exists at this gym.")
        return name


class WorkoutPlanExerciseSerializer(serializers.ModelSerializer):
    # Read-only nested representation alongside the writable `exercise`
    # id field, so a plan-detail response is immediately useful (exercise
    # name/muscle group inline) without a client having to make a
    # follow-up request per exercise. Purely additive: the writable
    # `exercise` field is unchanged, so this doesn't affect existing
    # request shapes — only enriches responses, which is why it's safe
    # to add now ahead of future member-facing plan-viewing features.
    exercise_detail = ExerciseSerializer(source="exercise", read_only=True)

    class Meta:
        model = WorkoutPlanExercise
        fields = [
            "id",
            "workout_plan",
            "exercise",
            "exercise_detail",
            "order",
            "sets",
            "reps",
            "rest_seconds",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["workout_plan"].queryset = WorkoutPlan.objects.for_tenant(request.tenant)
            self.fields["exercise"].queryset = Exercise.objects.for_tenant(request.tenant)

    def validate_workout_plan(self, workout_plan):
        request = self.context.get("request")
        if request is not None and workout_plan.gym_id != request.tenant.id:
            raise serializers.ValidationError("Workout plan does not belong to this gym.")
        return workout_plan

    def validate_exercise(self, exercise):
        request = self.context.get("request")
        if request is not None and exercise.gym_id != request.tenant.id:
            raise serializers.ValidationError("Exercise does not belong to this gym.")
        return exercise


class WorkoutPlanSerializer(serializers.ModelSerializer):
    exercises = WorkoutPlanExerciseSerializer(many=True, read_only=True)
    created_by_name = serializers.SerializerMethodField()

    def get_created_by_name(self, plan) -> str:
        from apps.core.display import display_name

        return display_name(plan.created_by.user) if plan.created_by_id else ""

    class Meta:
        model = WorkoutPlan
        fields = [
            "id",
            "name",
            "description",
            "created_by",
            "created_by_name",
            "difficulty_level",
            "is_active",
            "exercises",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            self.fields["created_by"].queryset = Trainer.objects.for_tenant(request.tenant)

    def validate_created_by(self, created_by):
        request = self.context.get("request")
        if request is not None and created_by.gym_id != request.tenant.id:
            raise serializers.ValidationError("Trainer does not belong to this gym.")
        return created_by

    def validate_name(self, name):
        request = self.context.get("request")
        if request is not None and getattr(request, "tenant", None) is not None:
            queryset = WorkoutPlan.objects.for_tenant(request.tenant).filter(name=name)
            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError("A workout plan with this name already exists at this gym.")
        return name
