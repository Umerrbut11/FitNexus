"""
Serializers for the Dashboard API.

Every section of every dashboard reuses an existing serializer
directly — nothing here re-shapes data any other app's serializer
already shapes correctly. The only two new serializers
(ExpiringMembershipSerializer, PendingPaymentSerializer) exist because
their underlying data (apps.analytics.services.get_expiring_memberships/
get_pending_payments) is itself new this milestone — there's nothing
to reuse for those two specifically.
"""

from rest_framework import serializers

from apps.analytics.serializers import (
    AttendanceAnalyticsSerializer,
    BookingAnalyticsSerializer,
    ClassAnalyticsSerializer,
    MembershipAnalyticsSerializer,
    PeriodSerializer,
    RevenueAnalyticsSerializer,
    TrainerAnalyticsSerializer,
    WorkoutAnalyticsSerializer,
)
from apps.bookings.serializers import BookingSerializer
from apps.classes.serializers import ClassSessionSerializer
from apps.memberships.serializers import MembershipSerializer
from apps.notifications.serializers import NotificationSerializer


class ExpiringMembershipSerializer(serializers.Serializer):
    membership_id = serializers.CharField()
    user_id = serializers.IntegerField()
    user_name = serializers.CharField()
    plan_name = serializers.CharField()
    end_date = serializers.DateField()
    days_remaining = serializers.IntegerField()


class PendingPaymentSerializer(serializers.Serializer):
    payment_id = serializers.CharField()
    user_id = serializers.IntegerField()
    user_name = serializers.CharField()
    amount_due = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField()
    status = serializers.CharField()
    due_date = serializers.DateField()
    is_overdue = serializers.BooleanField()


class BusinessDashboardSerializer(serializers.Serializer):
    period = PeriodSerializer()
    membership = MembershipAnalyticsSerializer()
    revenue = RevenueAnalyticsSerializer()
    attendance = AttendanceAnalyticsSerializer()
    classes = ClassAnalyticsSerializer()
    bookings = BookingAnalyticsSerializer()
    trainers = TrainerAnalyticsSerializer()
    workouts = WorkoutAnalyticsSerializer()
    expiring_memberships = ExpiringMembershipSerializer(many=True)
    pending_payments = PendingPaymentSerializer(many=True)
    todays_sessions = ClassSessionSerializer(many=True)


class TrainerDashboardSerializer(serializers.Serializer):
    period = PeriodSerializer()
    trainer = TrainerAnalyticsSerializer()
    workouts = WorkoutAnalyticsSerializer()
    todays_sessions = ClassSessionSerializer(many=True)


class MemberDashboardSerializer(serializers.Serializer):
    membership = MembershipSerializer(allow_null=True)
    upcoming_bookings = BookingSerializer(many=True)
    unread_notification_count = serializers.IntegerField()
    recent_notifications = NotificationSerializer(many=True)
