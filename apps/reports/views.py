"""
Views for the Reports API.

Permission model is deliberately NOT a static per-action role list —
unlike every other app, WHICH role check applies depends on
`report_type`, a value inside the request body (create) or on the
already-persisted row (retrieve/destroy). This is the same situation
Bookings solved by resolving ownership inside perform_create() rather
than via a purely declarative permission_classes list: the check
genuinely can't be expressed statically here either.

get_queryset() does the real gatekeeping for list/retrieve: rows for
report types the requester's role can't access are filtered out
entirely (not merely permission-denied per-row), and trainer-scoped
report types are further filtered to the requester's own rows for a
non-staff Trainer — exactly the same two-layer model Analytics itself
uses (role gates the domain, self-scoping gates the rows within it).

No PUT/PATCH — a generated report is an immutable snapshot by design
(the whole point of this milestone); only GET/POST/DELETE are exposed.
"""

from django.db.models import Q
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasGymRole
from apps.core.permissions import IsTenantScoped
from apps.reports.models import GeneratedReport
from apps.reports.serializers import GeneratedReportDetailSerializer, GeneratedReportListSerializer
from apps.reports.services import BUSINESS_ROLES, REPORT_TYPE_CONFIG, generate_report
from apps.trainers.models import Trainer

ANY_STAFF_OR_TRAINER_ROLES = ("owner", "manager", "front_desk", "trainer")


class GeneratedReportViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "list":
            return GeneratedReportListSerializer
        return GeneratedReportDetailSerializer

    def get_queryset(self):
        queryset = GeneratedReport.objects.for_tenant(self.request.tenant)
        is_staff = HasGymRole(*BUSINESS_ROLES)().has_permission(self.request, self)
        if is_staff:
            return queryset

        # Non-staff: only report types their role is allowed to see at
        # all, per REPORT_TYPE_CONFIG — the same domain gate Analytics
        # enforces (e.g. Front Desk never sees Revenue rows, full stop,
        # not just Revenue *data*).
        allowed_types = [
            report_type
            for report_type, config in REPORT_TYPE_CONFIG.items()
            if HasGymRole(*config["roles"])().has_permission(self.request, self)
        ]
        queryset = queryset.filter(report_type__in=allowed_types)

        # Further self-scope trainer-scoped types to the requester's
        # own rows — a Trainer shouldn't see another trainer's report
        # requests even at the metadata level. Safe to check "trainer"
        # role alone (not also excluding front_desk): GymMembership
        # enforces exactly one role per (gym, user), so reaching this
        # branch with the trainer role already means front_desk is
        # impossible for this user at this gym.
        if HasGymRole("trainer")().has_permission(self.request, self):
            trainer_scoped_types = [rt for rt, c in REPORT_TYPE_CONFIG.items() if c["trainer_scoped"]]
            queryset = queryset.filter(
                Q(report_type__in=trainer_scoped_types, requested_by=self.request.user)
                | ~Q(report_type__in=trainer_scoped_types)
            )
        return queryset

    def get_permissions(self):
        # Broad gate here (any real gym role except member); the
        # precise per-report-type check happens in perform_create /
        # get_queryset, where report_type is actually known.
        if self.action == "destroy":
            return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*BUSINESS_ROLES)()]
        return [IsAuthenticated(), IsTenantScoped(), HasGymRole(*ANY_STAFF_OR_TRAINER_ROLES)()]

    def perform_create(self, serializer):
        report_type = serializer.validated_data["report_type"]
        config = REPORT_TYPE_CONFIG.get(report_type)
        if config is None:
            raise PermissionDenied("Unsupported report type.")

        if not HasGymRole(*config["roles"])().has_permission(self.request, self):
            self.permission_denied(self.request, message=f"You do not have access to {report_type} reports.")

        trainer = None
        if config["trainer_scoped"]:
            is_staff = HasGymRole(*BUSINESS_ROLES)().has_permission(self.request, self)
            if not is_staff:
                trainer = Trainer.objects.for_tenant(self.request.tenant).filter(user=self.request.user).first()
                if trainer is None:
                    self.permission_denied(self.request, message="You do not have a trainer profile at this gym.")

        report = serializer.save(gym=self.request.tenant, requested_by=self.request.user)
        generate_report(report, trainer=trainer)
