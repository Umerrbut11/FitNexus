"""
Views for the Workouts API.

Permission model, per approved architecture:

  Exercise catalog:
    Owner/Manager/Trainer — full CRUD.
    Front Desk — read-only.
    Member — no access.

  WorkoutPlan:
    Owner/Manager — full CRUD on every plan at the gym.
    Trainer — may create; may view every plan at the gym; may edit or
      delete ONLY plans they themselves authored (created_by == their
      own Trainer profile).
    Front Desk — read-only.
    Member — no access.

  WorkoutPlanExercise:
    Inherits its parent WorkoutPlan's permissions exactly — if a
    trainer cannot modify the parent plan, they cannot modify its
    exercise entries either. Enforced via the same
    "created_by__user"-style traversal IsResourceOwner already
    supports.

Ownership is enforced at three layers, per the approved architecture:
  1. Queryset (list/retrieve are gym-wide for everyone with read
     access — trainers see all plans, not just their own, so queryset
     filtering isn't the ownership boundary here; object-level
     permission is).
  2. Object-level permission (IsResourceOwner("created_by__user") /
     IsResourceOwner("workout_plan__created_by__user")) — blocks
     direct-URL / crafted-request access to another trainer's plan on
     update/destroy, verified explicitly in tests.
  3. Serializer/view-level field restriction (perform_update) — a
     trainer editing their own plan may not reassign `created_by` to
     someone else, which would otherwise let them permanently
     transfer away (or hand off) editing rights without the other
     trainer's involvement.
"""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole, IsResourceOwner
from apps.core.permissions import IsTenantScoped
from apps.trainers.models import Trainer
from apps.workouts.models import Exercise, WorkoutPlan, WorkoutPlanExercise
from apps.workouts.serializers import ExerciseSerializer, WorkoutPlanExerciseSerializer, WorkoutPlanSerializer

STAFF_ROLES = ("owner", "manager")
CATALOG_WRITE_ROLES = ("owner", "manager", "trainer")
READ_ROLES = ("owner", "manager", "trainer", "front_desk")


class ExerciseViewSet(viewsets.ModelViewSet):
    serializer_class = ExerciseSerializer

    def get_queryset(self):
        return Exercise.objects.for_tenant(self.request.tenant)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*READ_ROLES)()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*CATALOG_WRITE_ROLES)()]

    def perform_create(self, serializer):
        serializer.save(gym=self.request.tenant)


class WorkoutPlanViewSet(viewsets.ModelViewSet):
    serializer_class = WorkoutPlanSerializer

    def get_queryset(self):
        # Trainers see every plan at the gym (per approved spec: "View
        # all workout plans within their gym") — the ownership boundary
        # for trainers lives in the write permissions below, not here.
        return (
            WorkoutPlan.objects.for_tenant(self.request.tenant)
            .select_related("created_by", "created_by__user")
            .prefetch_related("exercises__exercise")
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*READ_ROLES)()]
        if self.action == "create":
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*CATALOG_WRITE_ROLES)()]
        # update, partial_update, destroy: Owner/Manager act on any
        # plan; Trainer only on a plan they authored — enforced
        # object-level so a trainer can't reach another trainer's plan
        # by URL/id alone.
        return [
            IsAuthenticated(),
            IsTenantScoped(),
            (HasGymRole(*STAFF_ROLES) | (HasGymRole("trainer") & IsResourceOwner("created_by__user")))(),
        ]

    def perform_create(self, serializer):
        is_staff = HasGymRole(*STAFF_ROLES)().has_permission(self.request, self)
        requested_created_by = serializer.validated_data.get("created_by")

        if is_staff:
            # Owner/Manager may attribute authorship to any trainer at
            # the gym (e.g. entering a plan on a trainer's behalf).
            # created_by is required by the model, so it must be
            # present in the request either way.
            serializer.save(gym=self.request.tenant)
            return

        # Non-staff reaching this point already passed HasGymRole("trainer")
        # in get_permissions(). A trainer may only author plans as
        # themselves — never attribute a plan to another trainer,
        # which would silently hand that trainer edit rights they
        # never asked for.
        own_trainer = Trainer.objects.for_tenant(self.request.tenant).filter(user=self.request.user).first()
        if own_trainer is None:
            self.permission_denied(self.request, message="You do not have a trainer profile at this gym.")
        if requested_created_by is not None and requested_created_by.id != own_trainer.id:
            self.permission_denied(self.request, message="You may only create workout plans authored by yourself.")
        serializer.save(gym=self.request.tenant, created_by=own_trainer)

    def perform_update(self, serializer):
        """
        Object-level permission above already confirms the requester
        is either staff or the plan's own author. The one thing that
        check does NOT cover: a trainer editing their own plan
        reassigning `created_by` away to someone else in the same
        request. Only staff may change authorship.
        """
        is_staff = HasGymRole(*STAFF_ROLES)().has_permission(self.request, self)
        if not is_staff:
            instance = serializer.instance
            new_created_by = serializer.validated_data.get("created_by", instance.created_by)
            if new_created_by.id != instance.created_by_id:
                self.permission_denied(self.request, message="You may not reassign this workout plan's author.")
        serializer.save()


class WorkoutPlanExerciseViewSet(viewsets.ModelViewSet):
    serializer_class = WorkoutPlanExerciseSerializer

    def get_queryset(self):
        return WorkoutPlanExercise.objects.for_tenant(self.request.tenant).select_related(
            "workout_plan", "workout_plan__created_by", "workout_plan__created_by__user", "exercise"
        )

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*READ_ROLES)()]
        if self.action == "create":
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*CATALOG_WRITE_ROLES)()]
        # update, partial_update, destroy: inherits the parent
        # WorkoutPlan's exact ownership rule via the FK traversal.
        return [
            IsAuthenticated(),
            IsTenantScoped(),
            (HasGymRole(*STAFF_ROLES) | (HasGymRole("trainer") & IsResourceOwner("workout_plan__created_by__user")))(),
        ]

    def perform_create(self, serializer):
        """
        There's no WorkoutPlanExercise object yet at create time, so
        IsResourceOwner (object-level only) can't gate this — same
        situation Bookings solved by checking ownership explicitly in
        perform_create rather than via a permission class.
        """
        is_staff = HasGymRole(*STAFF_ROLES)().has_permission(self.request, self)
        workout_plan = serializer.validated_data["workout_plan"]
        if not is_staff and workout_plan.created_by.user_id != self.request.user.id:
            self.permission_denied(
                self.request, message="You may only add exercises to workout plans you created."
            )
        serializer.save(gym=self.request.tenant)
