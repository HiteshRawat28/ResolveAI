import asyncio
from collections.abc import Sequence
from uuid import UUID

from resolveai_simulator.domain.scenario_schemas import ScenarioRunResponse
from sqlalchemy import select

from resolveai_api.db.repositories import IncidentEventRepository, IncidentRepository
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
)
from resolveai_api.domain.models import (
    AgentRun,
    ApprovalAuditEvent,
    ApprovalRequest,
    Incident,
    IncidentEvent,
    InvariantViolation,
    ResolutionPlan,
    ToolExecution,
    User,
    WorkflowRun,
)
from resolveai_api.orchestration.durable import DurableWorkflowCoordinator
from resolveai_api.orchestration.service import ResolutionWorkflow
from resolveai_api.policy.schemas import AuthoritativeSnapshot
from resolveai_api.retrieval.service import KnowledgeRepository
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_api.tools.schemas import NotificationRecord

from .schemas import (
    ApprovalView,
    IncidentDetail,
    IncidentSummary,
    ScenarioLaunchResponse,
    WorkflowNodeView,
    WorkflowRecoveryView,
)

TERMINAL_STATUSES = {IncidentStatus.RESOLVED, IncidentStatus.FAILED, IncidentStatus.NEEDS_REVIEW}


class OperationsService:
    def __init__(
        self,
        database: TenantDatabase,
        simulator: SimulatorClient,
        workflow: ResolutionWorkflow,
        coordinator: DurableWorkflowCoordinator,
    ) -> None:
        self.database = database
        self.simulator = simulator
        self.workflow = workflow
        self.coordinator = coordinator

    async def list_incidents(self, context: TenantContext) -> list[IncidentSummary]:
        async with self.database.session(context) as session:
            incidents = await session.scalars(
                select(Incident)
                .where(Incident.tenant_id == context.tenant_id)
                .order_by(Incident.created_at.desc(), Incident.id)
            )
            return [self._summary(item) for item in incidents.all()]

    async def list_approvals(self, context: TenantContext) -> list[ApprovalView]:
        async with self.database.session(context) as session:
            approvals = (
                await session.scalars(
                    select(ApprovalRequest)
                    .where(ApprovalRequest.tenant_id == context.tenant_id)
                    .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id)
                )
            ).all()
            return [await self._approval_view(session, context, item) for item in approvals]

    async def launch(
        self,
        context: TenantContext,
        *,
        seed: int,
        idempotency_key: str,
    ) -> tuple[ScenarioLaunchResponse, bool]:
        correlation_key = f"scenario-launch:{idempotency_key}"
        async with self.database.session(context) as session:
            user = await session.scalar(
                select(User).where(
                    User.tenant_id == context.tenant_id,
                    User.id == context.actor_id,
                )
            )
            if user is None:
                raise LookupError("demo actor is not seeded")
            existing = await session.scalar(
                select(Incident).where(
                    Incident.tenant_id == context.tenant_id,
                    Incident.correlation_key == correlation_key,
                )
            )
            if existing is not None:
                event = next(
                    event
                    for event in await IncidentEventRepository(session, context).list_for_incident(
                        existing.id
                    )
                    if event.event_type == "scenario_launched"
                )
                if event.payload["seed"] != seed:
                    raise ValueError("idempotency key was reused with another seed")
                workflow_run = await session.scalar(
                    select(WorkflowRun).where(
                        WorkflowRun.tenant_id == context.tenant_id,
                        WorkflowRun.incident_id == existing.id,
                    )
                )
                if workflow_run is None:
                    raise RuntimeError("incident has no durable workflow run")
                return (
                    ScenarioLaunchResponse(
                        incident_id=existing.id,
                        scenario_run_id=UUID(event.payload["scenario_run_id"]),
                        payment_id=UUID(event.payload["payment_id"]),
                        status=existing.status.value,
                        workflow_run_id=workflow_run.id,
                    ),
                    False,
                )

        scenario_result = await self.simulator.request(
            tenant_id=context.tenant_id,
            method="POST",
            path="/internal/scenarios/payment_captured_order_missing/start",
            body={"seed": seed},
            idempotency_key=f"operations-{idempotency_key}",
            response_model=ScenarioRunResponse,
        )
        if scenario_result.error is not None:
            raise RuntimeError(scenario_result.error.code.value)
        scenario = ScenarioRunResponse.model_validate(scenario_result.payload)
        if scenario.payment_id is None:
            raise RuntimeError("scenario did not create a payment")
        incident = Incident(
            tenant_id=context.tenant_id,
            incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
            status=IncidentStatus.DETECTED,
            severity=IncidentSeverity.HIGH,
            title="Payment captured, order missing",
            description="Capture committed after an ambiguous timeout; no order exists.",
            correlation_key=correlation_key,
            version=1,
        )
        before = {
            "payment": scenario.state["authoritative"]["payment"],
            "orders": [],
            "notification": None,
        }
        async with self.database.session(context) as session:
            session.add(incident)
            await session.flush()
            session.add(
                IncidentEvent(
                    tenant_id=context.tenant_id,
                    incident_id=incident.id,
                    sequence=1,
                    event_type="scenario_launched",
                    actor_type=ActorType.USER,
                    actor_id=context.actor_id,
                    payload={
                        "scenario_id": scenario.scenario_id,
                        "scenario_run_id": str(scenario.id),
                        "payment_id": str(scenario.payment_id),
                        "seed": seed,
                        "fault": scenario.state["trigger"]["client_outcome"],
                        "before_state": before,
                    },
                )
            )
        workflow_run = await self.coordinator.create_run(
            context,
            incident_id=incident.id,
            payment_id=scenario.payment_id,
            scenario_run_id=scenario.id,
        )
        return (
            ScenarioLaunchResponse(
                incident_id=incident.id,
                scenario_run_id=scenario.id,
                payment_id=scenario.payment_id,
                status=incident.status.value,
                workflow_run_id=workflow_run.id,
            ),
            True,
        )

    async def run_workflow(
        self,
        context: TenantContext,
        launch: ScenarioLaunchResponse,
    ) -> None:
        try:
            await self.coordinator.execute(context, launch.workflow_run_id)
        except Exception:
            async with self.database.session(context) as session:
                incident = await IncidentRepository(session, context).get(
                    launch.incident_id, for_update=True
                )
                if incident is not None and incident.status not in TERMINAL_STATUSES:
                    incident.status = IncidentStatus.FAILED
                    incident.version += 1
                    events = await IncidentEventRepository(session, context).list_for_incident(
                        incident.id
                    )
                    session.add(
                        IncidentEvent(
                            tenant_id=context.tenant_id,
                            incident_id=incident.id,
                            sequence=len(events) + 1,
                            event_type="workflow_failed",
                            actor_type=ActorType.SYSTEM,
                            payload={"classification": "internal_workflow_failure"},
                        )
                    )

    async def get_detail(self, context: TenantContext, incident_id: UUID) -> IncidentDetail:
        async with self.database.session(context) as session:
            incident = await IncidentRepository(session, context).get(incident_id)
            if incident is None:
                raise LookupError("incident not found")
            events = await IncidentEventRepository(session, context).list_for_incident(incident_id)
            runs = (
                await session.scalars(
                    select(AgentRun)
                    .where(
                        AgentRun.tenant_id == context.tenant_id,
                        AgentRun.incident_id == incident_id,
                    )
                    .order_by(AgentRun.created_at, AgentRun.id)
                )
            ).all()
            tools = (
                await session.scalars(
                    select(ToolExecution)
                    .where(
                        ToolExecution.tenant_id == context.tenant_id,
                        ToolExecution.incident_id == incident_id,
                    )
                    .order_by(ToolExecution.created_at, ToolExecution.id)
                )
            ).all()
            plan = await session.scalar(
                select(ResolutionPlan)
                .where(
                    ResolutionPlan.tenant_id == context.tenant_id,
                    ResolutionPlan.incident_id == incident_id,
                )
                .order_by(ResolutionPlan.version.desc())
            )
            violations = (
                await session.scalars(
                    select(InvariantViolation)
                    .where(
                        InvariantViolation.tenant_id == context.tenant_id,
                        InvariantViolation.incident_id == incident_id,
                    )
                    .order_by(InvariantViolation.detected_at, InvariantViolation.id)
                )
            ).all()
            detail_seed = self._detail_seed(events)
            workflow_run = await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    WorkflowRun.incident_id == incident_id,
                )
            )
            approval = await session.scalar(
                select(ApprovalRequest)
                .join(
                    ResolutionPlan,
                    (ResolutionPlan.tenant_id == ApprovalRequest.tenant_id)
                    & (ResolutionPlan.id == ApprovalRequest.resolution_plan_id),
                )
                .where(
                    ApprovalRequest.tenant_id == context.tenant_id,
                    ResolutionPlan.incident_id == incident_id,
                )
            )
            approval_view = (
                await self._approval_view(session, context, approval) if approval else None
            )
            sources = await KnowledgeRepository.list_agent_sources(session, context, incident_id)

        after = await self._authoritative_state(context, detail_seed, tools)
        evidence, findings, roots, verification = self._structured_outputs(runs)
        return IncidentDetail(
            incident=self._summary(incident),
            scenario=detail_seed["scenario"],
            workflow_nodes=self._workflow_nodes(incident, runs, plan),
            evidence=evidence,
            findings=findings,
            root_causes=roots,
            sources=sources,
            tool_executions=[self._tool_view(item) for item in tools],
            resolution_plan=(
                {
                    "id": str(plan.id),
                    "version": plan.version,
                    "status": plan.status.value,
                    "plan_hash": plan.plan_hash,
                    "actions": plan.actions,
                    "verification_criteria": plan.verification_criteria,
                }
                if plan
                else None
            ),
            invariants=[
                {
                    "code": item.invariant_code,
                    "status": item.status.value,
                    "details": item.details,
                }
                for item in violations
            ],
            verification_results=verification,
            current_business_state=after,
            before_state=detail_seed["before_state"],
            after_state=after,
            workflow_recovery=self._workflow_recovery(workflow_run),
            approval=approval_view,
        )

    @staticmethod
    async def _approval_view(session, context, approval: ApprovalRequest) -> ApprovalView:
        plan = await session.scalar(
            select(ResolutionPlan).where(
                ResolutionPlan.tenant_id == context.tenant_id,
                ResolutionPlan.id == approval.resolution_plan_id,
            )
        )
        incident = await session.scalar(
            select(Incident).where(
                Incident.tenant_id == context.tenant_id,
                Incident.id == plan.incident_id,
            )
        )
        history = (
            await session.scalars(
                select(ApprovalAuditEvent)
                .where(
                    ApprovalAuditEvent.tenant_id == context.tenant_id,
                    ApprovalAuditEvent.approval_request_id == approval.id,
                )
                .order_by(ApprovalAuditEvent.created_at, ApprovalAuditEvent.id)
            )
        ).all()
        return ApprovalView(
            id=approval.id,
            incident_id=incident.id,
            incident_title=incident.title,
            resolution_plan_id=plan.id,
            plan_version=plan.version,
            plan_hash=approval.plan_hash,
            status=approval.status.value,
            risk_reasons=approval.risk_reasons,
            actions=plan.actions,
            verification_criteria=plan.verification_criteria,
            requested_at=approval.created_at,
            expires_at=approval.expires_at,
            decided_at=approval.decided_at,
            history=[
                {
                    "id": str(item.id),
                    "action": item.action,
                    "from_status": item.from_status,
                    "to_status": item.to_status,
                    "comment": item.comment,
                    "actor_id": str(item.actor_id) if item.actor_id else None,
                    "created_at": item.created_at.isoformat(),
                }
                for item in history
            ],
        )

    async def workflow_control(
        self, context: TenantContext, incident_id: UUID, action: str
    ) -> WorkflowRecoveryView:
        method = {
            "pause": self.coordinator.pause,
            "resume": self.coordinator.resume,
            "cancel": self.coordinator.cancel,
        }.get(action)
        if method is None:
            raise ValueError("unknown workflow action")
        run = await method(context, incident_id)
        return self._workflow_recovery(run)

    async def workflow_checkpoints(self, context: TenantContext, incident_id: UUID) -> list[dict]:
        return await self.coordinator.checkpoints(context, incident_id)

    async def replay_checkpoint(
        self, context: TenantContext, incident_id: UUID, checkpoint_id: str
    ) -> dict:
        return await self.coordinator.replay(context, incident_id, checkpoint_id)

    async def stream_updates(self, context: TenantContext, incident_id: UUID):
        last_fingerprint = None
        while True:
            detail = await self.get_detail(context, incident_id)
            fingerprint = (
                detail.incident.status,
                detail.incident.updated_at,
                len(detail.tool_executions),
                len(detail.evidence),
                len(detail.sources),
                detail.workflow_recovery.status if detail.workflow_recovery else None,
                detail.workflow_recovery.checkpoint_id if detail.workflow_recovery else None,
                detail.approval.status if detail.approval else None,
                len(detail.approval.history) if detail.approval else 0,
            )
            if fingerprint != last_fingerprint:
                yield f"event: incident.updated\ndata: {detail.model_dump_json()}\n\n"
                last_fingerprint = fingerprint
            if detail.incident.status in {item.value for item in TERMINAL_STATUSES}:
                break
            if detail.workflow_recovery and detail.workflow_recovery.status in {
                "cancelled",
                "succeeded",
                "timed_out",
                "dead_letter",
            }:
                break
            await asyncio.sleep(0.2)

    async def _authoritative_state(
        self,
        context: TenantContext,
        seed: dict,
        tools: Sequence[ToolExecution],
    ) -> dict:
        snapshot_result = await self.simulator.request(
            tenant_id=context.tenant_id,
            method="GET",
            path="/internal/invariants/snapshot",
            response_model=AuthoritativeSnapshot,
        )
        if snapshot_result.error is not None:
            return {"available": False, "error": snapshot_result.error.code.value}
        snapshot = AuthoritativeSnapshot.model_validate(snapshot_result.payload)
        payment_id = UUID(seed["payment_id"])
        payment = next((item for item in snapshot.payments if item.id == payment_id), None)
        orders = [item for item in snapshot.orders if item.payment_id == payment_id]
        notification = None
        notification_id = next(
            (
                UUID(item.output_payload["notification"]["id"])
                for item in tools
                if item.tool_name == "send_notification"
                and item.output_payload
                and item.output_payload.get("notification")
            ),
            None,
        )
        if notification_id:
            result = await self.simulator.request(
                tenant_id=context.tenant_id,
                method="GET",
                path=f"/internal/notifications/{notification_id}",
                response_model=NotificationRecord,
            )
            if result.error is None:
                notification = NotificationRecord.model_validate(result.payload).model_dump(
                    mode="json"
                )
        return {
            "available": True,
            "payment": payment.model_dump(mode="json") if payment else None,
            "orders": [item.model_dump(mode="json") for item in orders],
            "notification": notification,
        }

    @staticmethod
    def _detail_seed(events: Sequence[IncidentEvent]) -> dict:
        launched = next((item for item in events if item.event_type == "scenario_launched"), None)
        if launched is None:
            return {
                "payment_id": str(UUID(int=0)),
                "scenario": {"id": "seed", "fault": None},
                "before_state": {},
            }
        return {
            "payment_id": launched.payload["payment_id"],
            "scenario": {
                "id": launched.payload["scenario_id"],
                "run_id": launched.payload["scenario_run_id"],
                "seed": launched.payload["seed"],
                "fault": launched.payload["fault"],
            },
            "before_state": launched.payload["before_state"],
        }

    @staticmethod
    def _structured_outputs(runs: Sequence[AgentRun]) -> tuple[list, list, list, list]:
        evidence: list = []
        findings: list = []
        roots: list = []
        verification: list = []
        for run in runs:
            output = run.output_summary or {}
            run_evidence = output.get("evidence")
            if isinstance(run_evidence, list):
                evidence.extend(run_evidence)
            elif run_evidence:
                evidence.append(run_evidence)
            if output.get("finding"):
                findings.append(output["finding"])
            roots.extend(output.get("root_causes", []))
            verification.extend(output.get("results", []))
        return evidence, findings, roots, verification

    @staticmethod
    def _workflow_nodes(
        incident: Incident,
        runs: Sequence[AgentRun],
        plan: ResolutionPlan | None,
    ) -> list[WorkflowNodeView]:
        tasks = {str(run.input_summary.get("task")): run.status.value for run in runs}
        terminal = incident.status in TERMINAL_STATUSES
        statuses = {
            "supervisor": (
                "completed" if incident.status is not IncidentStatus.DETECTED else "active"
            ),
            "payment_investigator": tasks.get("payment", "pending"),
            "order_investigator": tasks.get("order", "pending"),
            "inventory_investigator": tasks.get("inventory", "pending"),
            "planner": tasks.get("planner", "pending"),
            "policy_risk_check": (
                "completed" if plan and plan.status.value != "proposed" else "pending"
            ),
            "executor": tasks.get("executor", "pending"),
            "verifier": tasks.get("verifier", "pending"),
        }
        if terminal:
            statuses = {
                key: ("completed" if value == "succeeded" else value)
                for key, value in statuses.items()
            }
        labels = {
            "supervisor": "Supervisor",
            "payment_investigator": "Payment investigator",
            "order_investigator": "Order investigator",
            "inventory_investigator": "Inventory investigator",
            "planner": "Resolution planner",
            "policy_risk_check": "Policy & risk",
            "executor": "Action executor",
            "verifier": "Independent verifier",
        }
        return [
            WorkflowNodeView(
                id=key,
                label=labels[key],
                lane=(
                    "control" if key in {"supervisor", "planner", "policy_risk_check"} else "agent"
                ),
                status=value,
            )
            for key, value in statuses.items()
        ]

    @staticmethod
    def _tool_view(item: ToolExecution) -> dict:
        return {
            "id": str(item.id),
            "tool": item.tool_name,
            "status": item.status.value,
            "attempts": (item.output_payload or {}).get("attempts", 0),
            "error_code": item.error_code,
            "started_at": item.started_at.isoformat() if item.started_at else None,
            "completed_at": item.completed_at.isoformat() if item.completed_at else None,
        }

    @staticmethod
    def _summary(incident: Incident) -> IncidentSummary:
        return IncidentSummary(
            id=incident.id,
            title=incident.title,
            incident_type=incident.incident_type.value,
            severity=incident.severity.value,
            status=incident.status.value,
            correlation_key=incident.correlation_key,
            created_at=incident.created_at,
            updated_at=incident.updated_at,
        )

    @staticmethod
    def _workflow_recovery(run: WorkflowRun | None) -> WorkflowRecoveryView | None:
        if run is None:
            return None
        return WorkflowRecoveryView(
            run_id=run.id,
            status=run.status.value,
            current_node=run.current_node,
            next_nodes=run.next_nodes,
            checkpoint_id=run.checkpoint_id,
            attempt_count=run.attempt_count,
            max_attempts=run.max_attempts,
            deadline_at=run.deadline_at,
            lease_expires_at=run.lease_expires_at,
            last_error_code=run.last_error_code,
            replay_count=run.replay_count,
        )
