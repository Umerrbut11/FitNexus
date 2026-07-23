from rest_framework import serializers

from apps.classes.models import ClassSchedule, ClassSession, ClassType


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
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is not None:
            fields["class_type"].queryset = ClassType.objects.for_tenant(tenant)
        return fields


class ClassSessionSerializer(serializers.ModelSerializer):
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
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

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
