"""
Application-wide custom exceptions.

Services should raise these rather than generic `Exception` /
`ValueError`, so views and API exception handlers can translate them
into consistent, predictable HTTP responses.
"""


class FitNexusError(Exception):
    """Base class for all application-specific exceptions."""


class TenantMismatchError(FitNexusError):
    """
    Raised when an operation is attempted across tenant boundaries —
    e.g. a service function receives a resource belonging to a
    different gym than the resolved request tenant.
    """


class BusinessRuleViolation(FitNexusError):
    """
    Raised by the service layer when a domain business rule is
    violated (e.g. double-booking a full class, cancelling an
    already-completed session). Distinct from validation errors,
    which belong at the serializer/form layer.
    """


class InsufficientPermissionError(FitNexusError):
    """
    Raised by service-layer functions when an operation is attempted
    by a user lacking the required per-tenant role, as a defense-in-
    depth check independent of the DRF permission layer.
    """
