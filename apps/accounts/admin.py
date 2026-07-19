from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm

from apps.accounts.models import GymMembership, User


class UserCreationFormWithEmail(AdminUserCreationForm):
    """
    Django's AdminUserCreationForm.Meta.fields is hardcoded to
    ("username",) — it is NOT derived from USERNAME_FIELD. Since this
    project sets USERNAME_FIELD = "email", the default admin add-user
    form would silently create users with a blank email: unable to
    authenticate at all (email is required to log in), and the second
    such user would fail outright on the unique email constraint.

    This is the smallest fix: same base form, same behavior, with
    email added to the fields it actually collects.
    """

    class Meta(AdminUserCreationForm.Meta):
        fields = ("username", "email")


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """
    Extends Django's built-in UserAdmin rather than starting from
    ModelAdmin — UserAdmin already handles password hashing widgets,
    permission/group management, and the add/change form split
    correctly. Only the field lists are adjusted to surface email
    (our unique identifier) alongside username.
    """

    add_form = UserCreationFormWithEmail
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "email", "usable_password", "password1", "password2"),
            },
        ),
    )

    list_display = ("username", "email", "first_name", "last_name", "is_staff", "is_active")
    list_filter = ("is_staff", "is_superuser", "is_active")
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("username",)


@admin.register(GymMembership)
class GymMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "role", "is_active")
    list_filter = ("role", "is_active", "gym")
    search_fields = ("user__username", "user__email", "gym__name")
    autocomplete_fields = ("user",)
    list_select_related = ("user", "gym")
    ordering = ("gym", "role", "user__username")
    readonly_fields = ("id", "created_at", "updated_at")
