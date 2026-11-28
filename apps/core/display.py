"""Readable names for users in API responses (shown by the web pages)."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers


def display_name(user) -> str:
    if user is None:
        return ""
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.email


@extend_schema_field(OpenApiTypes.STR)
class UserNameField(serializers.Field):
    """Read-only "First Last" (or email) for a user foreign key, e.g. UserNameField("user")."""

    def __init__(self, attr: str, **kwargs):
        self.attr = attr
        kwargs.update(source="*", read_only=True)
        super().__init__(**kwargs)

    def to_representation(self, obj):
        return display_name(getattr(obj, self.attr, None))


@extend_schema_field(OpenApiTypes.STR)
class UserEmailField(serializers.Field):
    def __init__(self, attr: str, **kwargs):
        self.attr = attr
        kwargs.update(source="*", read_only=True)
        super().__init__(**kwargs)

    def to_representation(self, obj):
        user = getattr(obj, self.attr, None)
        return user.email if user is not None else ""
