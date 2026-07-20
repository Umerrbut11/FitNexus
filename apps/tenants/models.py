"""
Tenant models.

`Gym` is the tenant root for the entire platform. Every tenant-scoped
model (via `apps.core.models.TenantScopedModel`) carries a `gym`
ForeignKey pointing here. `Gym` itself is deliberately NOT
tenant-scoped — it IS the tenant.

Ownership/role assignment (Owner, Manager, Trainer, FrontDesk, Member)
is intentionally absent from this model — it lives on
`accounts.GymMembership` (Phase 4), per the Phase 1 decision that a
person's role is per-tenant, not a flat field on User or Gym.
"""

from django.core.validators import RegexValidator
from django.conf import settings
from django.db import models, transaction

from apps.core.models import TimeStampedModel, UUIDPrimaryKeyModel

# Subdomains (used for tenant resolution — see core.middleware) cannot
# contain underscores, unlike Django's default SlugField validator.
# This restricts slugs to what's actually valid as a DNS label.
subdomain_slug_validator = RegexValidator(
    regex=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    message=(
        "Slug must be lowercase letters, numbers, and hyphens only "
        "(no underscores or leading/trailing hyphens) — it is used "
        "directly as a DNS subdomain label."
    ),
)


class Gym(UUIDPrimaryKeyModel, TimeStampedModel):
    """
    A single tenant on the platform: a gym, studio, or personal
    trainer's business. UUID primary key because gym IDs are exposed
    in JWT claims, API headers, and subdomains — a sequential integer
    would leak total tenant count.
    """

    class BusinessType(models.TextChoices):
        GYM = "gym", "Gym"
        YOGA_STUDIO = "yoga_studio", "Yoga Studio"
        CROSSFIT = "crossfit", "CrossFit Box"
        BOXING_CLUB = "boxing_club", "Boxing Club"
        PERSONAL_TRAINER = "personal_trainer", "Personal Trainer"
        OTHER = "other", "Other"

    name = models.CharField(max_length=150, db_index=True)
    slug = models.SlugField(
        max_length=63,
        unique=True,
        validators=[subdomain_slug_validator],
        help_text="Used as the tenant's subdomain, e.g. 'ironclad' for ironclad.fitnexus.com.",
    )
    business_type = models.CharField(
        max_length=20,
        choices=BusinessType.choices,
        default=BusinessType.GYM,
    )

    email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=20, blank=True)
    website = models.URLField(blank=True)

    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state_province = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=2, blank=True, help_text="ISO 3166-1 alpha-2 country code.")

    timezone = models.CharField(
        max_length=63,
        default="UTC",
        help_text="IANA timezone name, e.g. 'America/New_York'. Used for class scheduling.",
    )
    currency = models.CharField(
        max_length=3,
        default="PKR",
        help_text="ISO 4217 currency code used for this gym's membership pricing.",
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive gyms are excluded from tenant resolution — used to suspend access without deleting data.",
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "gym"
        verbose_name_plural = "gyms"
        constraints = [
            models.CheckConstraint(
                check=models.Q(currency__regex=r"^[A-Z]{3}$"),
                name="gym_currency_iso4217_format",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "business_type"]),
        ]

    def __str__(self) -> str:
        return self.name


class GymOrganization(UUIDPrimaryKeyModel, TimeStampedModel):
    """Experimental model retained for migration research; Gym is canonical.

    Do not use this model for new tenant-scoped business data, permissions,
    or public APIs. The established tenant root is Gym with
    accounts.GymMembership.
    """

    name = models.CharField(max_length=150)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_organizations",
    )

    class Meta:
        ordering = ("name",)
        verbose_name = "gym organization"
        verbose_name_plural = "gym organizations"

    def __str__(self) -> str:
        return self.name


class TenantMembership(models.Model):
    """Experimental organization membership retained for migration research.

    This is not the authorization source of truth. New code must use
    accounts.GymMembership against the canonical Gym tenant system.
    """

    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        TRAINER = "TRAINER", "Trainer"
        MEMBER = "MEMBER", "Member"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="tenant_memberships",
    )
    organization = models.ForeignKey(
        GymOrganization,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "organization"),
                name="unique_tenant_membership_per_user_organization",
            )
        ]
        ordering = ("organization__name", "user__email")

    def __str__(self) -> str:
        return f"{self.user} - {self.organization} ({self.role})"
