"""
Serializers for the Reports API.

Two serializers, not one, deliberately: GeneratedReportListSerializer
never touches `file`, so listing N reports never opens N files.
GeneratedReportDetailSerializer includes the parsed snapshot — used
only for retrieve/create responses, where opening exactly one file is
the whole point. This mirrors the same "don't do expensive per-row
work in a list endpoint" discipline as WorkoutPlanViewSet's
select_related/prefetch_related fix — same principle, applied to file
I/O instead of DB queries.
"""

from rest_framework import serializers

from apps.reports.models import GeneratedReport
from apps.reports.services import read_report_snapshot


class GeneratedReportListSerializer(serializers.ModelSerializer):
    class Meta:
        model = GeneratedReport
        fields = [
            "id",
            "report_type",
            "status",
            "period_start",
            "period_end",
            "requested_by",
            "requested_at",
            "completed_at",
            "error_message",
        ]
        read_only_fields = fields


class GeneratedReportDetailSerializer(serializers.ModelSerializer):
    data = serializers.SerializerMethodField()

    class Meta:
        model = GeneratedReport
        fields = [
            "id",
            "report_type",
            "status",
            "period_start",
            "period_end",
            "requested_by",
            "requested_at",
            "completed_at",
            "error_message",
            "data",
        ]
        read_only_fields = ["id", "status", "requested_by", "requested_at", "completed_at", "error_message", "data"]

    def get_data(self, obj):
        snapshot = read_report_snapshot(obj)
        return snapshot["data"] if snapshot is not None else None

    def validate(self, attrs):
        """
        Mirrors GeneratedReport.clean()'s period_start/period_end
        both-or-neither pairing at the DRF layer, same reasoning as
        every other model clean()-to-serializer-validate() mapping in
        this project — a clean 400 instead of an unhandled
        ValidationError surfacing as a 500.
        """
        period_start = attrs.get("period_start")
        period_end = attrs.get("period_end")
        if bool(period_start) != bool(period_end):
            raise serializers.ValidationError(
                {"period_end": "period_start and period_end must both be set, or both left empty."}
            )
        if period_start and period_end and period_end < period_start:
            raise serializers.ValidationError({"period_end": "period_end must be on or after period_start."})
        return attrs
