"""
Services layer for Tenant Management and Gym Onboarding.

Handles business logic for creating gyms with initial owner membership
and updating gym profiles within atomic database transactions.
"""

from django.db import transaction

from apps.accounts.models import GymMembership
from apps.tenants.models import Gym


def create_gym_with_owner(gym_data: dict, owner) -> tuple[Gym, GymMembership]:
    """
    Creates a new Gym and provisions an initial GymMembership for the
    given owner user with the OWNER role.

    Executed inside an atomic transaction so a failed role creation
    never leaves an orphaned, ownerless Gym row.
    """
    with transaction.atomic():
        gym = Gym(**gym_data)
        gym.full_clean()
        gym.save()

        membership = GymMembership.objects.create(
            gym=gym,
            user=owner,
            role=GymMembership.Role.OWNER,
            is_active=True,
        )
        return gym, membership


def update_gym(gym: Gym, data: dict) -> Gym:
    """
    Updates fields on an existing Gym instance, validating via full_clean()
    before persisting changes.
    """
    for attr, value in data.items():
        setattr(gym, attr, value)
    gym.full_clean()
    gym.save()
    return gym
