"""
Analytics app — deliberately has no models.

Per the Phase 1 architecture, `analytics` is read-only relative to
every other domain app: it queries existing tables (Membership,
Payment, Booking, CheckIn, ClassSession, etc.) and produces derived
aggregates — it never owns source-of-truth data.

This app intentionally has zero models in Phase 3. The only
justification for an analytics-owned table would be a materialized
aggregate (e.g. a nightly attendance-rate snapshot), which requires a
populating mechanism (a scheduled job or service) that doesn't exist
yet and is explicitly out of scope for a database-only phase. Adding
such a table now, with nothing to ever populate it, would be dead
schema.

The indexes needed for future analytics queries already exist on the
source models — e.g. CheckIn's (gym, checked_in_at) index was added
specifically with attendance-rate reporting in mind (see attendance
app). When a real aggregation/reporting service is built in a later
phase, it queries those existing tables directly; nothing here needs
to change to support that.
"""
