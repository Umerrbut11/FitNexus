from datetime import datetime, timedelta

from rest_framework import serializers

from apps.classes.models import ClassSchedule, ClassSession, ClassType
from apps.classes.services import build_availability_lookup, is_within_availability_lookup, is_within_trainer_availability


class ClassTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClassType
        fields = (
            "id",
            "name",
            "description",
            "default_duration_minutes",
            "default_capacity",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class ClassScheduleSerializer(serializers.ModelSerializer):
    # Informational only, per the approved non-blocking design (see
    # apps/classes/services.py's module docstring for why this never
    # rejects a schedule) — True/False when the instructor has
    # TrainerAvailability data, None when they have no Trainer profile
    # at all and there's genuinely nothing to check against.
    within_trainer_availability = serializers.SerializerMethodField()

    class Meta:
        model = ClassSchedule
        fields = (
            "id",
            "class_type",
            "instructor",
            "day_of_week",
            "start_time",
            "duration_minutes",
            "capacity",
            "recurrence_start_date",
            "recurrence_end_date",
            "is_active",
            "within_trainer_availability",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "within_trainer_availability", "created_at", "updated_at")

    def get_within_trainer_availability(self, obj):
        end_time = (
            datetime.combine(obj.recurrence_start_date, obj.start_time) + timedelta(minutes=obj.duration_minutes)
        ).time()
        lookup = self.context.get("availability_lookup")
        if lookup is not None:
            return is_within_availability_lookup(lookup, obj.instructor_id, obj.day_of_week, obj.start_time, end_time)
        return is_within_trainer_availability(obj.gym, obj.instructor, obj.day_of_week, obj.start_time, end_time)

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is not None:
            fields["class_type"].queryset = ClassType.objects.for_tenant(tenant)
        return fields


class ClassSessionSerializer(serializers.ModelSerializer):
    within_trainer_availability = serializers.SerializerMethodField()

    class Meta:
        model = ClassSession
        fields = (
            "id",
            "class_type",
            "schedule",
            "instructor",
            "date",
            "start_time",
            "end_time",
            "capacity",
            "status",
            "location",
            "notes",
            "within_trainer_availability",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "within_trainer_availability", "created_at", "updated_at")

    def get_within_trainer_availability(self, obj):
        lookup = self.context.get("availability_lookup")
        if lookup is not None:
            return is_within_availability_lookup(lookup, obj.instructor_id, obj.date.weekday(), obj.start_time, obj.end_time)
        return is_within_trainer_availability(obj.gym, obj.instructor, obj.date.weekday(), obj.start_time, obj.end_time)

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is not None:
            fields["class_type"].queryset = ClassType.objects.for_tenant(tenant)
            fields["schedule"].queryset = ClassSchedule.objects.for_tenant(tenant)
        return fields

    def validate(self, attrs):
        attrs = super().validate(attrs)
        start_time = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end_time = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if start_time is not None and end_time is not None and end_time <= start_time:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        return attrs
