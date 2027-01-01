"""
Core abstract base models.

These are architectural building blocks shared across every domain app.
No app-specific business logic lives here — only reusable structural
concerns: timestamps, soft-delete, and tenant scoping.
"""

import uuid

from django.db import models


class TimeStampedModel(models.Model):
    """
    Abstract base providing created/updated timestamps.

    Every model in the system should inherit this (directly or via
    another abstract base) so we have consistent audit-friendly
    timestamps without repeating field definitions.
    """

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeleteQuerySet(models.QuerySet):
    """
    QuerySet that excludes soft-deleted rows by default and provides
    explicit escape hatches for when deleted rows are genuinely needed
    (e.g. admin recovery tools, audit trails).

    `.delete()` is deliberately overridden to soft-delete, mirroring
    SoftDeleteModel.delete()'s instance-level override. Without this,
    a bulk `SomeModel.objects.filter(...).delete()` would silently
    fall through to Django's default QuerySet.delete() — a real,
    permanent delete with real FK cascades — defeating soft-delete for
    exactly the kind of bulk operation (cleanup scripts, admin bulk
    actions, scheduled jobs) most likely to use a queryset delete in
    the first place. Discovered via direct testing during the
    Notifications milestone; the gap predates it and affects every
    model built on SoftDeleteModel/TenantScopedSoftDeleteModel.
    """

    def alive(self):
        return self.filter(is_deleted=False)

    def dead(self):
        return self.filter(is_deleted=True)

    def delete(self):
        from django.utils import timezone

        return self.update(is_deleted=True, deleted_at=timezone.now())

    def hard_delete(self):
        """Explicit escape hatch for genuinely permanent bulk deletion."""
        return super().delete()


class SoftDeleteManager(models.Manager):
    """
    Default manager for soft-deletable models. Returns only
    non-deleted rows unless `.all_with_deleted()` is explicitly used.
    """

    def get_queryset(self):
        return SoftDeleteQuerySet(self.model, using=self._db).alive()

    def all_with_deleted(self):
        return SoftDeleteQuerySet(self.model, using=self._db)


class SoftDeleteModel(models.Model):
    """
    Abstract base for models that should never be hard-deleted for
    audit/business-record reasons (e.g. bookings, memberships,
    payments). Hard deletes remain reserved for genuinely disposable
    data (e.g. expired tokens), which should NOT inherit this class.
    """

    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = SoftDeleteManager()

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False):
        """
        Overrides hard delete with a soft delete. Callers that truly
        need a hard delete must use `hard_delete()` explicitly — this
        makes destructive intent visible and greppable in code review.

        Uses validate=False (available on TenantScopedModel, which
        every concrete user of SoftDeleteModel in this project
        combines with via TenantScopedSoftDeleteModel): this save()
        call only flips is_deleted/deleted_at, so re-running full_clean
        business-rule validation here would be unnecessary overhead at
        best and a surprising failure mode at worst — the object was
        already valid; deleting it shouldn't require re-proving that.
        """
        from django.utils import timezone

        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_deleted", "deleted_at"], validate=False)

    def hard_delete(self, using=None, keep_parents=False):
        super().delete(using=using, keep_parents=keep_parents)


class TenantScopedQuerySet(models.QuerySet):
    """
    QuerySet that enforces tenant scoping. `for_tenant()` is the
    explicit, safe way to scope a query. Views/services should
    default to this rather than filtering on `gym=` manually so the
    intent (and the safety guarantee) is consistent everywhere.
    """

    def for_tenant(self, gym):
        return self.filter(gym=gym)


class TenantScopedManager(models.Manager):
    """
    Default manager for tenant-scoped models.

    IMPORTANT ARCHITECTURAL RULE:
    This manager does NOT auto-filter by the current request's tenant
    at the manager level — Django managers have no reliable per-request
    state without contextvars/thread-locals, which introduce their own
    correctness risks (leaking across async tasks, tests, management
    commands). Instead, tenant scoping is enforced explicitly via:

      1. `TenantScopedManager.for_tenant(gym)` — the mandatory entry
         point for all tenant-scoped queries in views/services/selectors.
      2. PostgreSQL Row-Level Security policies (configured in Phase 5)
         as a database-level backstop, keyed to a session variable set
         by `core.middleware.TenantMiddleware` per request.
      3. Mandatory cross-tenant leakage tests (Phase 5+) asserting that
         `for_tenant(gym_a)` never returns `gym_b`'s rows.

    Calling `.objects.all()` directly on a tenant-scoped model without
    going through `for_tenant()` is a code-review red flag — it should
    only ever happen in explicitly platform-level contexts (e.g. the
    SuperAdmin cross-tenant billing dashboard), and even then must be
    deliberate and reviewed.
    """

    def get_queryset(self):
        return TenantScopedQuerySet(self.model, using=self._db)

    def for_tenant(self, gym):
        return self.get_queryset().for_tenant(gym)


class TenantScopedModel(models.Model):
    """
    Abstract base for every model that belongs to a single Gym
    (tenant). Concrete apps (memberships, classes, bookings, etc.)
    inherit this rather than redefining a `gym` FK independently, so
    the field name, related_name convention, and manager are
    guaranteed consistent across the whole codebase.

    Automatically validates via full_clean() before every save().
    This closes a well-known Django gap: plain .save() /
    .objects.create() do NOT call clean()/full_clean() automatically,
    so the cross-tenant consistency checks defined in each model's
    own clean() (e.g. "this Booking's session must belong to the same
    gym as this Booking") were previously only enforced when a caller
    remembered to call full_clean() explicitly — flagged in the
    Phase 3 architecture audit as a real, live gap. Centralizing the
    fix here, the common ancestor of every tenant-scoped business
    model, means it applies universally with zero duplicated
    boilerplate in any individual model.

    For legitimate cases where re-validation is unnecessary or
    actively undesirable (trusted bulk/internal operations — see
    SoftDeleteModel.delete()'s use of this below), pass
    `validate=False` explicitly to save(). This is a visible,
    per-call opt-out, not a silent global toggle. Note this does NOT
    apply to bulk_create()/bulk_update(), which bypass save()/this
    validation entirely regardless — that's existing, unrelated
    Django behavior, not something this change introduces.
    """

    gym = models.ForeignKey(
        "tenants.Gym",
        on_delete=models.PROTECT,
        related_name="%(class)ss",
    )

    objects = TenantScopedManager()

    class Meta:
        abstract = True

    def save(self, *args, validate: bool = True, **kwargs):
        if validate:
            self.full_clean()
        super().save(*args, **kwargs)


class TenantScopedTimeStampedModel(TenantScopedModel, TimeStampedModel):
    """
    Convenience base combining tenant scoping with timestamps — the
    most common combination for domain models (Booking, ClassSession,
    Membership, etc.).
    """

    class Meta:
        abstract = True


class TenantScopedSoftDeleteQuerySet(TenantScopedQuerySet, SoftDeleteQuerySet):
    """
    Combines tenant scoping and soft-delete filtering. Needed because
    TenantScopedModel and SoftDeleteModel each define their own
    `objects` manager independently — plain multiple inheritance of
    both abstract bases lets Python's MRO silently pick only ONE of
    them for `objects`, dropping the other's behavior entirely. Models
    needing both (Membership, Payment, Transaction — anything that is
    both a business/billing record AND tenant-owned) must use
    `TenantScopedSoftDeleteModel` below instead of inheriting
    TenantScopedModel and SoftDeleteModel side by side.
    """


class TenantScopedSoftDeleteManager(models.Manager):
    def get_queryset(self):
        return TenantScopedSoftDeleteQuerySet(self.model, using=self._db).alive()

    def for_tenant(self, gym):
        return self.get_queryset().for_tenant(gym)

    def all_with_deleted(self):
        return TenantScopedSoftDeleteQuerySet(self.model, using=self._db)


class TenantScopedSoftDeleteModel(TenantScopedModel, TimeStampedModel, SoftDeleteModel):
    """
    Abstract base for models that are both tenant-owned AND
    soft-deletable business records. Explicitly overrides `objects`
    with the combined manager — do not inherit TenantScopedModel and
    SoftDeleteModel directly on the same concrete model; use this
    instead.
    """

    objects = TenantScopedSoftDeleteManager()

    class Meta:
        abstract = True


class UUIDPrimaryKeyModel(models.Model):
    """
    Optional abstract base for models where a UUID primary key is
    preferable to a sequential integer (e.g. any model whose ID may be
    exposed in public-facing URLs/APIs where sequential IDs would leak
    business volume information, such as total bookings created).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class IdempotencyKey(models.Model):
    """
    Checklist 2027-01-02: a POST that moves money (record a payment, a transaction, start an
    online checkout) sent twice with the same `Idempotency-Key` header is done once; the second
    time the stored answer is sent back. See apps/core/idempotency.py.

    One row per (gym, user, key). `request_hash` covers the method, path and body, so the same
    key with other data is refused. The row is written in the request's own transaction
    (ATOMIC_REQUESTS), so a request that fails leaves no key behind and can be sent again.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gym = models.ForeignKey("tenants.Gym", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField()
    response = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["gym", "user", "key"], name="uniq_idempotency_key_per_user"),
        ]


class ErrorEvent(models.Model):
    """
    Built-in error tracking (checklist 2027-01-02): one row per kind of crash per gym, counted.
    Only the error type, the URL pattern or task name, and the innermost line of our own code are
    kept, never the message, the request body or member data. Nothing is sent to an outside
    service. Errors without a gym (before sign-in, scheduled jobs) have gym = NULL and are seen by
    Django admins only. See apps/core/error_log.py.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gym = models.ForeignKey("tenants.Gym", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    fingerprint = models.CharField(max_length=64)
    source = models.CharField(max_length=10, choices=[("web", "web"), ("task", "task")])
    error_type = models.CharField(max_length=100)
    location = models.CharField(max_length=200)
    route = models.CharField(max_length=200)
    count = models.PositiveIntegerField(default=1)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now_add=True, db_index=True)
    last_request_id = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["gym", "fingerprint"], name="uniq_error_per_gym"),
            models.UniqueConstraint(
                fields=["fingerprint"], condition=models.Q(gym__isnull=True), name="uniq_error_without_gym"
            ),
        ]
