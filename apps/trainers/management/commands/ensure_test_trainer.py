from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import GymMembership, User
from apps.tenants.models import Gym
from apps.trainers.models import Trainer


class Command(BaseCommand):
    help = (
        "Ensure a Trainer user has an active Trainer profile in the gym "
        "identified by their active Trainer GymMembership."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            default="trainer@fitnexus.test",
            help="Trainer user's email address.",
        )
        parser.add_argument(
            "--gym-id",
            default=None,
            help="Optional gym UUID. Required only if the user has Trainer memberships in multiple gyms.",
        )
        parser.add_argument(
            "--bio",
            default="",
            help="Bio to use when a new Trainer profile is created.",
        )
        parser.add_argument(
            "--specialties",
            default="",
            help="Specialties to use when a new Trainer profile is created.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        gym_id = options["gym_id"]

        try:
            user = User.objects.get(email__iexact=email)
        except User.DoesNotExist as exc:
            raise CommandError(f"No user exists with email: {email}") from exc
        except User.MultipleObjectsReturned as exc:
            raise CommandError(f"Multiple users matched email: {email}") from exc

        memberships = GymMembership.objects.filter(
            user=user,
            role=GymMembership.Role.TRAINER,
            is_active=True,
        ).select_related("gym")

        if gym_id:
            try:
                gym = Gym.objects.get(pk=gym_id, is_active=True)
            except Gym.DoesNotExist as exc:
                raise CommandError(f"No active gym exists with UUID: {gym_id}") from exc

            membership = memberships.filter(gym=gym).first()
            if membership is None:
                raise CommandError(
                    f"{email} does not have an active Trainer membership at gym {gym.id}."
                )
        else:
            membership_list = list(memberships)
            if not membership_list:
                raise CommandError(
                    f"{email} has no active Trainer GymMembership. "
                    "Assign the user the Trainer role for a gym first."
                )
            if len(membership_list) > 1:
                gyms = ", ".join(str(m.gym_id) for m in membership_list)
                raise CommandError(
                    "The user has active Trainer memberships in multiple gyms. "
                    f"Re-run with --gym-id. Matching gyms: {gyms}"
                )
            membership = membership_list[0]
            gym = membership.gym

        trainer = Trainer.objects.filter(gym=gym, user=user).first()

        if trainer is not None:
            if not trainer.is_active:
                trainer.is_active = True
                trainer.save(update_fields=["is_active", "updated_at"])
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Reactivated existing Trainer profile {trainer.id} "
                        f"for {email} at {gym.name} ({gym.id})."
                    )
                )
            else:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Trainer profile already exists: {trainer.id} "
                        f"for {email} at {gym.name} ({gym.id})."
                    )
                )
            return

        trainer = Trainer.objects.create(
            gym=gym,
            user=user,
            bio=options["bio"],
            specialties=options["specialties"],
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Created Trainer profile {trainer.id} for {email} "
                f"at {gym.name} ({gym.id})."
            )
        )
