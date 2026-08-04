"""
Dashboard app — intentionally has no models of its own.

This app is pure read-only orchestration: every card it exposes is
computed by apps.analytics.services (Membership, Revenue, Attendance,
Classes, Bookings, Trainers, Workouts, plus the two new
get_expiring_memberships()/get_pending_payments() helpers added for
this milestone) or reused directly from Memberships/Bookings/
Notifications' own already-self-scoped querysets and serializers. No
new persistent data is introduced anywhere in this milestone.
"""
