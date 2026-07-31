"""
Payments app — intentionally has no models of its own.

PaymentMethod, Payment, and Transaction remain in
apps.memberships.models, the single source of truth for all payment
data. This app imports and operates on them directly rather than
duplicating or relocating them.
"""
