"""
Payments app — intentionally registers nothing here.

PaymentMethod, Payment, and Transaction are already registered in
apps.memberships.admin, where the models themselves live. Registering
them again here would raise Django's AlreadyRegistered error.
"""
