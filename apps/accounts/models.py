"""
Custom user model and per-tenant role assignment.

AUTH_USER_MODEL was locked to 'accounts.User' in Phase 2 specifically
so no migration would ever run against Django's default
django.contrib.auth.User — swapping it out afterward requires a
destructive data migration. This model is the concrete class that
decision points at.

GymMembership is the per-tenant role through-model specified in the
Phase 1 permission model: a person's role (Owner/Manager/Trainer/
FrontDesk/Member) is per-gym, not a flat field on User — the same
person can be an Owner at one gym and a Member at another. It reuses
TenantScopedModel exactly as every other per-gym relationship in this
project does (same pattern as trainers.Trainer), not a new one.

The platform-wide "rare, coarse" role axis from Phase 1 (SuperAdmin
vs everyone else) is already fully covered by AbstractUser's built-in
is_staff/is_superuser — no separate field or model needed for it.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel, UUIDPrimaryKeyModel


class User(AbstractUser):
    """
    Platform-wide user identity. A single User may hold different
    roles at different gyms simultaneously (see Phase 1's permission
    model) — that mapping lives on GymMembership below, not here.

    Email is the login identifier (USERNAME_FIELD) and is required
    and unique: it's the platform's primary contact channel
    (notifications, password resets) and a more reliable unique
    identifier across tenants than username. `username` remains a
    real, required field (Django's AbstractUser machinery still uses
    it, and it's useful for display/admin purposes) — it's just no
    longer what a person logs in with.
    """

    email = models.EmailField(unique=True)

    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        TRAINER = "TRAINER", "Trainer"
        MEMBER = "MEMBER", "Member"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        db_table = "accounts_user"
        verbose_name = "user"
        verbose_name_plural = "users"

    def __str__(self) -> str:
        return self.email or self.username


class GymMembership(UUIDPrimaryKeyModel, TenantScopedModel, TimeStampedModel):
    """
    A User's role at a specific Gym. One role per (gym, user) pair —
    not a set of simultaneous roles. If a person's actual permissions
    need to compose (e.g. an Owner implicitly getting Trainer-level
    access), that's a service-layer/permission-class concern for a
    later milestone, not a data-modeling one; modeling multiple
    simultaneous roles now would be a premature abstraction with no
    established requirement.

    Not soft-deleted: `is_active` suspends access without deleting
    the row, the same catalog/config-entity convention already used
    for Trainer/MembershipPlan/ClassType — a role assignment is a
    settings-like fact, not an audit/financial record.

    `user` uses PROTECT, matching the project default for FKs to
    significant business/access-control records (Membership.user,
    Booking.user, Trainer.user, etc.) — this is NOT the same category
    as NotificationPreference.user's deliberate CASCADE deviation.
    A role assignment determines what someone can access; it should
    never silently vanish via a user deletion elsewhere in the system.

    No `invited_by`/invitation-acceptance workflow — direct
    assignment is the simpler correct scope for this milestone; an
    invitation flow is a real future feature, not required to make
    role assignment functional.
    """

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        TRAINER = "trainer", "Trainer"
        FRONT_DESK = "front_desk", "Front Desk"
        MEMBER = "member", "Member"

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="gym_memberships")
    role = models.CharField(max_length=20, choices=Role.choices, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["gym", "role", "user__username"]
        verbose_name = "gym membership"
        verbose_name_plural = "gym memberships"
        constraints = [
            models.UniqueConstraint(fields=["gym", "user"], name="uniq_gymmembership_gym_user"),
        ]
        indexes = [
            models.Index(fields=["gym", "role"]),
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.get_role_display()} @ {self.gym.name}"

