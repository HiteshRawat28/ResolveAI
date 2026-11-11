from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select

from resolveai_api.db.repositories import IncidentRepository
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ApprovalStatus,
    IncidentStatus,
    ResolutionPlanStatus,
    UserRole,
    UserStatus,
    WorkflowRunStatus,
)
from resolveai_api.domain.models import (
    ApprovalAuditEvent,
    ApprovalRequest,
    Incident,
    ResolutionPlan,
    User,
    WorkflowRun,
)
from resolveai_api.orchestration.durable import DurableWorkflowCoordinator
from resolveai_api.security.context import TenantContext

AUTHORIZED_ROLES = {UserRole.APPROVER, UserRole.ADMIN}


class ApprovalAuthorizationError(PermissionError):
    pass


class ApprovalConflictError(ValueError):
    pass


class ApprovalService:
    def __init__(self, database: TenantDatabase, coordinator: DurableWorkflowCoordinator) -> None:
        self.database = database
        self.coordinator = coordinator

    async def list(self, context: TenantContext) -> list[ApprovalRequest]:
        async with self.database.session(context) as session:
            records = await session.scalars(
                select(ApprovalRequest)
                .where(ApprovalRequest.tenant_id == context.tenant_id)
                .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id)
            )
            return list(records)

    async def decide(
        self,
        context: TenantContext,
        approval_id: UUID,
        action: str,
        comment: str | None,
    ) -> tuple[ApprovalRequest, UUID, UUID | None]:
        target = {
            "approve": ApprovalStatus.APPROVED,
            "reject": ApprovalStatus.REJECTED,
            "request-changes": ApprovalStatus.REQUEST_CHANGES,
        }.get(action)
        if target is None:
            raise ApprovalConflictError("unknown approval action")
        if context.role not in AUTHORIZED_ROLES:
            raise ApprovalAuthorizationError("approver or admin role required")

        workflow_run_id: UUID | None = None
        expired = False
        async with self.database.session(context) as session:
            actor = await session.scalar(
                select(User).where(
                    User.tenant_id == context.tenant_id,
                    User.id == context.actor_id,
                )
            )
            if (
                actor is None
                or actor.status is not UserStatus.ACTIVE
                or actor.role not in AUTHORIZED_ROLES
                or actor.role is not context.role
            ):
                raise ApprovalAuthorizationError("active approver identity required")
            request = await session.scalar(
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.tenant_id == context.tenant_id,
                    ApprovalRequest.id == approval_id,
                )
                .with_for_update()
            )
            if request is None:
                raise LookupError("approval request not found")
            plan = await session.scalar(
                select(ResolutionPlan)
                .where(
                    ResolutionPlan.tenant_id == context.tenant_id,
                    ResolutionPlan.id == request.resolution_plan_id,
                )
                .with_for_update()
            )
            if plan is None:
                raise LookupError("resolution plan not found")
            incident = await IncidentRepository(session, context).get(
                plan.incident_id, for_update=True
            )
            if incident is None:
                raise LookupError("incident not found")
            if request.status is not ApprovalStatus.PENDING:
                raise ApprovalConflictError("approval request is no longer pending")
            now = datetime.now(UTC)
            if request.expires_at is not None and request.expires_at <= now:
                expired = True
                request.status = ApprovalStatus.EXPIRED
                request.decided_at = now
                self._audit(
                    session,
                    request,
                    incident,
                    action="expire",
                    actor_id=context.actor_id,
                    from_status=ApprovalStatus.PENDING,
                    comment="Approval expired before a decision could be applied.",
                )
            else:
                if plan.plan_hash != request.plan_hash:
                    raise ApprovalConflictError("resolution plan changed after approval request")

                request.status = target
                request.decided_by_user_id = context.actor_id
                request.decided_at = now
                request.reason = comment
                if target is ApprovalStatus.APPROVED:
                    plan.status = ResolutionPlanStatus.APPROVED
                    incident.status = IncidentStatus.APPROVED
                elif target is ApprovalStatus.REJECTED:
                    plan.status = ResolutionPlanStatus.REJECTED
                    incident.status = IncidentStatus.NEEDS_REVIEW
                else:
                    plan.status = ResolutionPlanStatus.SUPERSEDED
                    incident.status = IncidentStatus.NEEDS_REVIEW
                incident.version += 1
                run = await session.scalar(
                    select(WorkflowRun)
                    .where(
                        WorkflowRun.tenant_id == context.tenant_id,
                        WorkflowRun.incident_id == incident.id,
                    )
                    .with_for_update()
                )
                if run is not None:
                    workflow_run_id = run.id
                    if target is ApprovalStatus.APPROVED:
                        run.status = WorkflowRunStatus.PENDING
                        run.paused_at = None
                        run.lease_owner = None
                        run.lease_expires_at = None
                        run.deadline_at = now + self.coordinator.workflow_timeout
                    else:
                        run.status = WorkflowRunStatus.CANCELLED
                        run.completed_at = now
                        run.lease_owner = None
                        run.lease_expires_at = None
                self._audit(
                    session,
                    request,
                    incident,
                    action=action,
                    actor_id=context.actor_id,
                    from_status=ApprovalStatus.PENDING,
                    comment=comment,
                )
            incident_id = incident.id
        if expired:
            raise ApprovalConflictError("approval request has expired")
        return request, incident_id, workflow_run_id

    @staticmethod
    def _audit(
        session,
        request: ApprovalRequest,
        incident: Incident,
        *,
        action: str,
        actor_id: UUID | None,
        from_status: ApprovalStatus | None,
        comment: str | None,
    ) -> None:
        session.add(
            ApprovalAuditEvent(
                tenant_id=request.tenant_id,
                approval_request_id=request.id,
                incident_id=incident.id,
                plan_hash=request.plan_hash,
                action=action,
                actor_id=actor_id,
                from_status=from_status.value if from_status else None,
                to_status=request.status.value,
                comment=comment,
                details={"resolution_plan_id": str(request.resolution_plan_id)},
            )
        )
