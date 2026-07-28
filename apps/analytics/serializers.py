"""
Serializers for the Analytics API.

These are plain `Serializer`s, not `ModelSerializer`s — there is no
model; every domain function in services.py returns a computed dict.
Declaring fields explicitly (rather than returning raw dicts straight
from the view) buys two things worth the extra code: a documented,
stable response contract for drf-spectacular's OpenAPI schema (which
every future consumer — dashboard, mobile app, Reports module —
depends on), and a single place to change a field's shape without
hunting through service functions.

Every domain response is wrapped in the same envelope via
AnalyticsResponseSerializer's shape: {"period": {...}, "data": {...}}.
This consistency is deliberate (approved architecture decision) so a
future `/analytics/dashboard/` aggregator can combine multiple
domains' responses predictably, and so no frontend code needs
per-endpoint special-casing to find "where the numbers are."

List-shaped breakdowns (plan_distribution, daily_attendance, etc.)
use DictField-typed ListFields rather than one dedicated serializer
class per breakdown shape — these vary per domain and are genuinely
simple key/value rows; a dedicated nested serializer for each would be
the "unnecessary abstraction" the approved architecture explicitly
asks to avoid.
"""

from rest_framework import serializers


class PeriodSerializer(serializers.Serializer):
    label = serializers.CharField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class MembershipAnalyticsSerializer(serializers.Serializer):
    active_members = serializers.IntegerField()
    expired_memberships = serializers.IntegerField()
    new_members = serializers.IntegerField()
    renewals = serializers.IntegerField()
    churned_memberships = serializers.IntegerField()
    membership_growth = serializers.IntegerField()
    plan_distribution = serializers.ListField(child=serializers.DictField())


class RevenueAnalyticsSerializer(serializers.Serializer):
    total_revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    monthly_revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    estimated_mrr = serializers.DecimalField(max_digits=12, decimal_places=2)
    revenue_trend = serializers.ListField(child=serializers.DictField())
    revenue_by_plan = serializers.ListField(child=serializers.DictField())


class AttendanceAnalyticsSerializer(serializers.Serializer):
    total_check_ins = serializers.IntegerField()
    distinct_attendees = serializers.IntegerField()
    attendance_rate_percent = serializers.FloatField()
    daily_attendance = serializers.ListField(child=serializers.DictField())
    peak_attendance_hours = serializers.ListField(child=serializers.DictField())
    most_active_members = serializers.ListField(child=serializers.DictField())


class ClassAnalyticsSerializer(serializers.Serializer):
    average_utilization_percent = serializers.FloatField()
    cancelled_sessions = serializers.IntegerField()
    most_popular_classes = serializers.ListField(child=serializers.DictField())
    least_popular_classes = serializers.ListField(child=serializers.DictField())


class TrainerAnalyticsSerializer(serializers.Serializer):
    trainers = serializers.ListField(child=serializers.DictField())


class BookingAnalyticsSerializer(serializers.Serializer):
    total_bookings = serializers.IntegerField()
    booking_rate_percent = serializers.FloatField()
    cancellation_rate_percent = serializers.FloatField()
    no_show_rate_percent = serializers.FloatField()
    booking_trends = serializers.ListField(child=serializers.DictField())


class WorkoutAnalyticsSerializer(serializers.Serializer):
    workout_plans_created = serializers.IntegerField()
    exercise_popularity = serializers.ListField(child=serializers.DictField())
    most_trained_muscle_groups = serializers.ListField(child=serializers.DictField())
    plans_by_trainer = serializers.ListField(child=serializers.DictField(), required=False)
