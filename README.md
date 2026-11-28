# FitNexus — Members Management Serializer Fix

This is a minimal fix for the Members Management implementation.

## Problem

`MemberViewSet` passes a combined object:

- `user`
- `gym_membership`
- `membership`

to `ManagedMemberSerializer`.

The serializer's writable fields (`email`, `first_name`, `last_name`) were
declared as top-level fields, so serialization of an existing member tried to
read `email` from the combined dictionary and raised `KeyError: 'email'`.

## Fix

`ManagedMemberSerializer.to_representation()` now explicitly flattens the
combined objects into the API response shape expected by the tests and UI.

This preserves the existing writable serializer behavior for POST/PATCH.

## No other changes

This ZIP changes only:

`apps/memberships/member_serializers.py`

It does NOT change:

- models
- migrations
- JWT authentication
- dashboard routing
- tenant middleware
- member routing
- payment/Stripe code

## Apply

Replace the matching file in your project:

`fitnexus/apps/memberships/member_serializers.py`

Then run:

```bat
python manage.py check
python manage.py makemigrations --check
python manage.py test apps.memberships apps.tenants apps.dashboard
```

Do not run the browser Members test until the test suite passes.

Expected:

```text
Ran 66 tests
OK
```
