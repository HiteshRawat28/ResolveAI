import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import perf_counter
from typing import Literal, TypeVar, cast
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy
from pydantic import BaseModel
from resolveai_common.logging import log_context
from resolveai_common.tracing import tracer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_api.approvals.risk import approval_risks
from resolveai_api.db.repositories import IncidentRepository, ResolutionPlanRepository
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import (
    ActorType,
    AgentRole,
    AgentRunStatus,
    ApprovalStatus,
    IncidentStatus,
    ResolutionPlanStatus,
)
from resolveai_api.domain.models import (
    AgentRun,
    ApprovalAuditEvent,
    ApprovalRequest,
    Incident,
    IncidentEvent,
    ResolutionPlan,
)
from resolveai_api.domain.services import IncidentService
from resolveai_api.llm.prompts import PromptRepository
from resolveai_api.llm.provider import (
    ModelProviderError,
    ScriptedModelProvider,
    StructuredModelProvider,
)
from resolveai_api.llm.schemas import (
    InvestigatorDecision,
    ModelCallResult,
    PlannerDecision,
    SupervisorDecision,
)
from resolveai_api.policy.engine import PolicyInvariantEngine
from resolveai_api.policy.schemas import PolicyDecision
from resolveai_api.retrieval.schemas import KnowledgeCategory, RetrievalQuery
from resolveai_api.retrieval.service import KnowledgeRepository
from resolveai_api.security.context import TenantContext
from resolveai_api.tools.client import SimulatorClient
from resolveai_api.tools.schemas import (
    IncidentEventsToolOutput,
    NotificationToolOutput,
    OrdersToolOutput,
    PaymentToolOutput,
    ToolErrorCode,
    ToolOutcome,
    ToolOutput,
)
from resolveai_api.tools.service import AgentToolLayer, ToolCallContext

from .schemas import (
    CandidateRootCause,
    Evidence,
    Finding,
    InvestigationTask,
    ResolutionPlanState,
    RiskDecision,
    ScriptedPlan,
    ToolExecutionSummary,
    VerificationResult,
    WorkflowFinalStatus,
    WorkflowIncident,
    WorkflowState,
)

ModelOutputT = TypeVar("ModelOutputT", bound=BaseModel)
logger = logging.getLogger(__name__)
workflow_tracer = tracer(__name__)
WORKFLOW_NODES = (
    "supervisor",
    "payment_investigator",
    "order_investigator",
    "inventory_investigator",
    "planner",
    "policy_risk_check",
    "executor",
    "verifier",
)


class TransientWorkflowError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class WorkflowRuntimeContext:
    tenant: TenantContext
    workflow_run_id: UUID | None = None


class ResolutionWorkflow:
    def __init__(
        self,
        database: TenantDatabase,
        simulator: SimulatorClient,
        *,
        model_provider: StructuredModelProvider | None = None,
        prompts: PromptRepository | None = None,
        high_value_refund_threshold: Decimal = Decimal("100.00"),
        approval_confidence_threshold: float = 0.75,
        approval_expiry_seconds: int = 900,
    ) -> None:
        self.database = database
        self.simulator = simulator
        self.model_provider = model_provider or ScriptedModelProvider()
        self.prompts = prompts or PromptRepository()
        self.high_value_refund_threshold = high_value_refund_threshold
        self.approval_confidence_threshold = approval_confidence_threshold
        self.approval_expiry_seconds = approval_expiry_seconds
        self.graph = self._build_graph()

    async def run(
        self,
        tenant: TenantContext,
        *,
        incident_id: UUID,
        payment_id: UUID,
        scenario_run_id: UUID | None = None,
    ) -> WorkflowState:
        initial = await self.initial_state(
            tenant,
            incident_id=incident_id,
            payment_id=payment_id,
            scenario_run_id=scenario_run_id,
        )
        result = await self.graph.ainvoke(initial, context=WorkflowRuntimeContext(tenant=tenant))
        return cast(WorkflowState, result)

    async def initial_state(
        self,
        tenant: TenantContext,
        *,
        incident_id: UUID,
        payment_id: UUID,
        scenario_run_id: UUID | None = None,
    ) -> WorkflowState:
        async with self.database.session(tenant) as session:
            incident = await IncidentRepository(session, tenant).get(incident_id)
            if incident is None:
                raise LookupError("incident not found in trusted tenant context")
            workflow_incident = self._workflow_incident(
                incident, payment_id=payment_id, scenario_run_id=scenario_run_id
            )
        return {
            "incident": workflow_incident,
            "investigation_tasks": [],
            "evidence": [],
            "findings": [],
            "candidate_root_causes": [],
            "resolution_plan": None,
            "risk_decisions": [],
            "tool_executions": [],
            "verification_results": [],
            "final_status": WorkflowFinalStatus.RUNNING,
            "completed_nodes": [],
        }

    def compile(self, checkpointer=None, *, interrupt_after=None):
        return self._build_graph(checkpointer, interrupt_after=interrupt_after)

    def _build_graph(self, checkpointer=None, *, interrupt_after=None):
        builder = StateGraph(WorkflowState, context_schema=WorkflowRuntimeContext)
        retry_reads = RetryPolicy(
            initial_interval=0.1,
            backoff_factor=2,
            max_interval=1,
            max_attempts=3,
            jitter=False,
            retry_on=TransientWorkflowError,
        )
        builder.add_node(
            "supervisor",
            self._observed_node("supervisor", self.supervisor),
            retry_policy=retry_reads,
        )
        builder.add_node(
            "payment_investigator",
            self._observed_node("payment_investigator", self.payment_investigator),
            retry_policy=retry_reads,
        )
        builder.add_node(
            "order_investigator",
            self._observed_node("order_investigator", self.order_investigator),
            retry_policy=retry_reads,
        )
        builder.add_node(
            "inventory_investigator",
            self._observed_node("inventory_investigator", self.inventory_investigator),
            retry_policy=retry_reads,
        )
        builder.add_node(
            "planner", self._observed_node("planner", self.planner), retry_policy=retry_reads
        )
        builder.add_node(
            "policy_risk_check",
            self._observed_node("policy_risk_check", self.policy_risk_check),
            retry_policy=retry_reads,
        )
        # Mutations are never blindly retried by LangGraph. Durable tool idempotency and
        # reconciliation own mutation retry semantics.
        builder.add_node(
            "executor",
            self._observed_node("executor", self.executor),
            retry_policy=RetryPolicy(max_attempts=1),
        )
        builder.add_node(
            "verifier", self._observed_node("verifier", self.verifier), retry_policy=retry_reads
        )
        builder.add_edge(START, "supervisor")
        builder.add_edge("supervisor", "payment_investigator")
        builder.add_edge("supervisor", "order_investigator")
        builder.add_edge("supervisor", "inventory_investigator")
        builder.add_edge(
            ["payment_investigator", "order_investigator", "inventory_investigator"],
            "planner",
        )
        builder.add_edge("planner", "policy_risk_check")
        builder.add_conditional_edges(
            "policy_risk_check",
            self._route_after_gate,
            {"continue": "executor", "stop": END},
        )
        builder.add_conditional_edges(
            "executor",
            self._route_after_gate,
            {"continue": "verifier", "stop": END},
        )
        builder.add_edge("verifier", END)
        return builder.compile(checkpointer=checkpointer, interrupt_after=interrupt_after)

    @staticmethod
    def _observed_node(
        node_name: str,
        handler: Callable[[WorkflowState, Runtime[WorkflowRuntimeContext]], Awaitable[dict]],
    ) -> Callable[[WorkflowState, Runtime[WorkflowRuntimeContext]], Awaitable[dict]]:
        async def observed(state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]) -> dict:
            incident = state["incident"]
            started = perf_counter()
            with (
                log_context(
                    correlation_id=str(incident.id),
                    incident_id=str(incident.id),
                    workflow_run_id=(
                        str(runtime.context.workflow_run_id)
                        if runtime.context.workflow_run_id
                        else None
                    ),
                    node=node_name,
                ),
                workflow_tracer.start_as_current_span(
                    f"workflow.{node_name}",
                    attributes={
                        "resolveai.correlation_id": str(incident.id),
                        "resolveai.incident_id": str(incident.id),
                        "resolveai.workflow.node": node_name,
                        "resolveai.workflow_run_id": (
                            str(runtime.context.workflow_run_id)
                            if runtime.context.workflow_run_id
                            else ""
                        ),
                        "resolveai.tenant_id": str(runtime.context.tenant.tenant_id),
                    },
                ) as span,
            ):
                logger.info("workflow_node_started")
                try:
                    result = await handler(state, runtime)
                except Exception:
                    logger.exception("workflow_node_failed")
                    raise
                duration_ms = round((perf_counter() - started) * 1000, 3)
                span.set_attribute("resolveai.duration_ms", duration_ms)
                span.set_attribute("resolveai.outcome", "succeeded")
                logger.info(
                    "workflow_node_completed",
                    extra={"duration_ms": duration_ms, "outcome": "succeeded"},
                )
                return result

        return observed

    @staticmethod
    def _route_after_gate(state: WorkflowState) -> Literal["continue", "stop"]:
        return "continue" if state["final_status"] is WorkflowFinalStatus.RUNNING else "stop"

    async def supervisor(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        incident_state = state["incident"]
        model_failed = False
        async with self.database.session(tenant) as session:
            incident = await IncidentRepository(session, tenant).get(incident_state.id)
            if incident is None:
                raise LookupError("incident not found")
            if incident.status is IncidentStatus.DETECTED:
                await self._transition(session, tenant, incident, IncidentStatus.INVESTIGATING)
                incident = await IncidentRepository(session, tenant).get(incident.id)
            run = await self._start_run(session, tenant, state, AgentRole.SUPERVISOR, "supervisor")
            model_result = await self._call_model(
                run,
                "supervisor.v1",
                {
                    "incident": incident_state.model_dump(mode="json"),
                    "available_read_capabilities": [
                        "query_payment",
                        "find_order_by_payment",
                        "retrieve_incident_events",
                    ],
                },
                SupervisorDecision,
            )
            if model_result is None:
                model_failed = True
                tasks: list[InvestigationTask] = []
            else:
                expected_nodes = {
                    "payment_investigator",
                    "order_investigator",
                    "inventory_investigator",
                }
                actual_nodes = {item.node for item in model_result.output.tasks}
                if actual_nodes != expected_nodes:
                    await self._complete_run(
                        run,
                        {
                            "model_call": model_result.usage.model_dump(mode="json"),
                            "error": {"code": "invalid_investigation_task_set"},
                        },
                        succeeded=False,
                    )
                    model_failed = True
                    tasks = []
                else:
                    tasks = [
                        InvestigationTask(
                            node=item.node,
                            objective=item.objective,
                            status="assigned",
                        )
                        for item in model_result.output.tasks
                    ]
                    await self._complete_run(
                        run,
                        {
                            "decision": model_result.output.model_dump(mode="json"),
                            "model_call": model_result.usage.model_dump(mode="json"),
                        },
                    )
        if model_failed:
            raise RuntimeError("supervisor model failed safely")
        return {
            "incident": self._workflow_incident(
                incident,
                payment_id=incident_state.payment_id,
                scenario_run_id=incident_state.scenario_run_id,
            ),
            "investigation_tasks": tasks,
            "completed_nodes": ["supervisor"],
        }

    async def payment_investigator(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        model_failed = False
        async with self.database.session(tenant) as session:
            run = await self._start_run(session, tenant, state, AgentRole.INVESTIGATOR, "payment")
            tools = self._tools(session)
            output = cast(
                PaymentToolOutput,
                await tools.invoke(
                    "query_payment",
                    {"payment_id": state["incident"].payment_id},
                    self._tool_context(tenant, state, run),
                ),
            )
            self._require_success(output, "payment investigation")
            payment = output.payment
            if payment is None:
                raise RuntimeError("payment query returned no payment")
            evidence = Evidence(
                id="payment.state",
                node="payment_investigator",
                source="query_payment",
                execution_id=output.execution_id,
                facts=payment.model_dump(mode="json"),
            )
            sources = await self._ground_sources(
                session,
                tenant,
                run,
                state,
                query="captured payment refund timeout reconciliation policy",
                categories=[
                    KnowledgeCategory.REFUND_POLICY,
                    KnowledgeCategory.SERVICE_DOCUMENTATION,
                    KnowledgeCategory.TENANT_OPERATING_RULE,
                ],
            )
            model_result = await self._call_model(
                run,
                "payment_investigator.v2",
                {
                    "payment": evidence.facts,
                    "evidence_id": evidence.id,
                    "retrieved_sources": sources,
                },
                InvestigatorDecision,
            )
            if model_result is None:
                model_failed = True
                finding = None
            else:
                finding = Finding(
                    id=f"payment.{model_result.output.finding_code.lower()}",
                    node="payment_investigator",
                    summary=model_result.output.summary,
                    evidence_ids=[evidence.id],
                )
                await self._complete_run(
                    run,
                    {
                        "evidence": evidence.model_dump(mode="json"),
                        "finding": finding.model_dump(mode="json"),
                        "source_references": self._source_references(sources),
                        "model_call": model_result.usage.model_dump(mode="json"),
                    },
                )
        if model_failed or finding is None:
            raise RuntimeError("payment investigator model failed safely")
        return {
            "investigation_tasks": [
                InvestigationTask(
                    node="payment_investigator",
                    objective="Confirm the authoritative payment outcome.",
                    status="completed",
                )
            ],
            "evidence": [evidence],
            "findings": [finding],
            "tool_executions": [
                self._tool_summary("payment_investigator", "query_payment", output)
            ],
            "completed_nodes": ["payment_investigator"],
        }

    async def order_investigator(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        model_failed = False
        async with self.database.session(tenant) as session:
            run = await self._start_run(session, tenant, state, AgentRole.INVESTIGATOR, "order")
            tools = self._tools(session)
            output = cast(
                OrdersToolOutput,
                await tools.invoke(
                    "find_order_by_payment",
                    {"payment_id": state["incident"].payment_id},
                    self._tool_context(tenant, state, run),
                ),
            )
            self._require_success(output, "order investigation")
            evidence = Evidence(
                id="order.by_payment",
                node="order_investigator",
                source="find_order_by_payment",
                execution_id=output.execution_id,
                facts={"orders": [order.model_dump(mode="json") for order in output.orders]},
            )
            sources = await self._ground_sources(
                session,
                tenant,
                run,
                state,
                query="payment captured order missing idempotent order recovery runbook",
                categories=[
                    KnowledgeCategory.ORDER_RECOVERY_RUNBOOK,
                    KnowledgeCategory.SERVICE_DOCUMENTATION,
                    KnowledgeCategory.HISTORICAL_INCIDENT,
                    KnowledgeCategory.TENANT_OPERATING_RULE,
                ],
            )
            model_result = await self._call_model(
                run,
                "order_investigator.v2",
                {
                    "payment_id": str(state["incident"].payment_id),
                    "orders": evidence.facts["orders"],
                    "evidence_id": evidence.id,
                    "retrieved_sources": sources,
                },
                InvestigatorDecision,
            )
            if model_result is None:
                model_failed = True
                finding = None
            else:
                finding = Finding(
                    id=f"order.{model_result.output.finding_code.lower()}",
                    node="order_investigator",
                    summary=model_result.output.summary,
                    evidence_ids=[evidence.id],
                )
                await self._complete_run(
                    run,
                    {
                        "evidence": evidence.model_dump(mode="json"),
                        "finding": finding.model_dump(mode="json"),
                        "source_references": self._source_references(sources),
                        "model_call": model_result.usage.model_dump(mode="json"),
                    },
                )
        if model_failed or finding is None:
            raise RuntimeError("order investigator model failed safely")
        return {
            "investigation_tasks": [
                InvestigationTask(
                    node="order_investigator",
                    objective="Find orders linked to the payment.",
                    status="completed",
                )
            ],
            "evidence": [evidence],
            "findings": [finding],
            "tool_executions": [
                self._tool_summary("order_investigator", "find_order_by_payment", output)
            ],
            "completed_nodes": ["order_investigator"],
        }

    async def inventory_investigator(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        model_failed = False
        async with self.database.session(tenant) as session:
            run = await self._start_run(session, tenant, state, AgentRole.INVESTIGATOR, "inventory")
            tools = self._tools(session)
            output = cast(
                IncidentEventsToolOutput,
                await tools.invoke(
                    "retrieve_incident_events",
                    {"incident_id": state["incident"].id},
                    self._tool_context(tenant, state, run),
                ),
            )
            self._require_success(output, "inventory investigation")
            evidence = Evidence(
                id="inventory.scope",
                node="inventory_investigator",
                source="retrieve_incident_events",
                execution_id=output.execution_id,
                facts={
                    "inventory_resource_referenced": False,
                    "incident_event_count": len(output.events),
                },
            )
            sources = await self._ground_sources(
                session,
                tenant,
                run,
                state,
                query="inventory reservation order recovery tenant operating rules",
                categories=[
                    KnowledgeCategory.SERVICE_DOCUMENTATION,
                    KnowledgeCategory.TENANT_OPERATING_RULE,
                ],
            )
            model_result = await self._call_model(
                run,
                "inventory_investigator.v2",
                {
                    "incident_scope": evidence.facts,
                    "evidence_id": evidence.id,
                    "retrieved_sources": sources,
                },
                InvestigatorDecision,
            )
            if model_result is None:
                model_failed = True
                finding = None
            else:
                finding = Finding(
                    id=f"inventory.{model_result.output.finding_code.lower()}",
                    node="inventory_investigator",
                    summary=model_result.output.summary,
                    evidence_ids=[evidence.id],
                )
                await self._complete_run(
                    run,
                    {
                        "evidence": evidence.model_dump(mode="json"),
                        "finding": finding.model_dump(mode="json"),
                        "source_references": self._source_references(sources),
                        "model_call": model_result.usage.model_dump(mode="json"),
                    },
                )
        if model_failed or finding is None:
            raise RuntimeError("inventory investigator model failed safely")
        return {
            "investigation_tasks": [
                InvestigationTask(
                    node="inventory_investigator",
                    objective="Determine whether inventory remediation is in scope.",
                    status="completed",
                )
            ],
            "evidence": [evidence],
            "findings": [finding],
            "tool_executions": [
                self._tool_summary("inventory_investigator", "retrieve_incident_events", output)
            ],
            "completed_nodes": ["inventory_investigator"],
        }

    async def planner(self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]) -> dict:
        tenant = runtime.context.tenant
        model_failed = False
        scripted_plan: ScriptedPlan | None = None
        plan: ResolutionPlan | None = None
        async with self.database.session(tenant) as session:
            run = await self._start_run(session, tenant, state, AgentRole.PLANNER, "planner")
            sources = await self._ground_sources(
                session,
                tenant,
                run,
                state,
                query="captured payment missing order recovery policy historical resolution",
                categories=list(KnowledgeCategory),
            )
            model_result = await self._call_model(
                run,
                "planner.v2",
                {
                    "incident": state["incident"].model_dump(mode="json"),
                    "evidence": [item.model_dump(mode="json") for item in state["evidence"]],
                    "findings": [item.model_dump(mode="json") for item in state["findings"]],
                    "retrieved_sources": sources,
                },
                PlannerDecision,
            )
            if model_result is None:
                model_failed = True
            else:
                try:
                    scripted_plan = self._compile_plan(state, model_result.output)
                except ValueError as exc:
                    await self._complete_run(
                        run,
                        {
                            "model_call": model_result.usage.model_dump(mode="json"),
                            "error": {"code": str(exc)},
                        },
                        succeeded=False,
                    )
                    model_failed = True
            if not model_failed and scripted_plan is not None and model_result is not None:
                version = (
                    await session.scalar(
                        select(func.max(ResolutionPlan.version)).where(
                            ResolutionPlan.tenant_id == tenant.tenant_id,
                            ResolutionPlan.incident_id == state["incident"].id,
                        )
                    )
                    or 0
                ) + 1
                actions = [action.model_dump(mode="json") for action in scripted_plan.actions]
                criteria = [{"description": item} for item in scripted_plan.verification_criteria]
                plan_hash = self._plan_hash(version, actions, criteria)
                plan = ResolutionPlan(
                    tenant_id=tenant.tenant_id,
                    incident_id=state["incident"].id,
                    version=version,
                    status=ResolutionPlanStatus.PROPOSED,
                    plan_hash=plan_hash,
                    actions=actions,
                    verification_criteria=criteria,
                    created_by_agent_run_id=run.id,
                )
                session.add(plan)
                incident = await IncidentRepository(session, tenant).get(state["incident"].id)
                await self._transition(session, tenant, incident, IncidentStatus.PLANNED, run.id)
                await self._complete_run(
                    run,
                    {
                        **scripted_plan.model_dump(mode="json"),
                        "source_references": self._source_references(sources),
                        "model_call": model_result.usage.model_dump(mode="json"),
                    },
                )
                await session.flush()
        if model_failed or scripted_plan is None or plan is None:
            raise RuntimeError("planner model failed safely")
        plan_state = ResolutionPlanState(
            id=plan.id,
            version=plan.version,
            plan_hash=plan.plan_hash,
            status=ResolutionPlanStatus.PROPOSED.value,
            actions=scripted_plan.actions,
            verification_criteria=scripted_plan.verification_criteria,
        )
        return {
            "incident": state["incident"].model_copy(
                update={"status": IncidentStatus.PLANNED, "version": state["incident"].version + 1}
            ),
            "candidate_root_causes": scripted_plan.root_causes,
            "resolution_plan": plan_state,
            "completed_nodes": ["planner"],
        }

    async def policy_risk_check(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        plan_state = state["resolution_plan"]
        if plan_state is None:
            raise RuntimeError("policy check requires a resolution plan")
        decisions: list[RiskDecision] = []
        async with self.database.session(tenant) as session:
            engine = PolicyInvariantEngine(
                session,
                self.simulator,
                high_value_refund_threshold=self.high_value_refund_threshold,
            )
            for index, action in enumerate(plan_state.actions):
                evaluation = await engine.preconditions(
                    tool_name=action.tool,
                    tool_input=action.input,
                    tenant=tenant,
                    incident_id=state["incident"].id,
                    resolution_plan_id=plan_state.id,
                )
                decisions.append(
                    RiskDecision(
                        action_index=index,
                        tool=action.tool,
                        decision=evaluation.decision,
                        violations=evaluation.violations,
                    )
                )
                if evaluation.decision is not PolicyDecision.ALLOW:
                    await engine.record_evaluation(tenant, state["incident"].id, evaluation)
            plan = await ResolutionPlanRepository(session, tenant).get(plan_state.id)
            incident = await IncidentRepository(session, tenant).get(state["incident"].id)
            allowed = all(item.decision is PolicyDecision.ALLOW for item in decisions)
            requires_approval = any(
                item.decision is PolicyDecision.REQUIRE_APPROVAL for item in decisions
            )
            risks = approval_risks(
                actions=[item.model_dump(mode="json") for item in plan_state.actions],
                root_causes=state["candidate_root_causes"],
                evidence_ids={item.id for item in state["evidence"]},
                policy_decisions=decisions,
                confidence_threshold=self.approval_confidence_threshold,
            )
            requires_approval = requires_approval or bool(risks)
            if allowed and not requires_approval:
                plan.status = ResolutionPlanStatus.APPROVED
                target = IncidentStatus.APPROVED
                final_status = WorkflowFinalStatus.RUNNING
            elif requires_approval:
                plan.status = ResolutionPlanStatus.AWAITING_APPROVAL
                target = IncidentStatus.AWAITING_APPROVAL
                final_status = WorkflowFinalStatus.RUNNING
                approval = ApprovalRequest(
                    tenant_id=tenant.tenant_id,
                    resolution_plan_id=plan.id,
                    plan_hash=plan.plan_hash,
                    risk_reasons=risks,
                    status=ApprovalStatus.PENDING,
                    requested_by_user_id=tenant.actor_id,
                    expires_at=datetime.now(UTC) + timedelta(seconds=self.approval_expiry_seconds),
                )
                session.add(approval)
                await session.flush()
                session.add(
                    ApprovalAuditEvent(
                        tenant_id=tenant.tenant_id,
                        approval_request_id=approval.id,
                        incident_id=state["incident"].id,
                        plan_hash=plan.plan_hash,
                        action="request",
                        actor_id=tenant.actor_id,
                        from_status=None,
                        to_status=ApprovalStatus.PENDING.value,
                        comment=None,
                        details={"risk_reasons": risks},
                    )
                )
            else:
                plan.status = ResolutionPlanStatus.FAILED
                target = IncidentStatus.FAILED
                final_status = WorkflowFinalStatus.FAILED
            await self._transition(session, tenant, incident, target)
            await self._append_event(
                session,
                tenant,
                state["incident"].id,
                "policy_evaluated",
                {
                    "decisions": [item.model_dump(mode="json") for item in decisions],
                    "approval_risks": risks,
                },
            )
        return {
            "incident": state["incident"].model_copy(
                update={"status": target, "version": state["incident"].version + 1}
            ),
            "resolution_plan": plan_state.model_copy(update={"status": plan.status.value}),
            "risk_decisions": decisions,
            "final_status": final_status,
            "completed_nodes": ["policy_risk_check"],
        }

    async def executor(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        plan_state = state["resolution_plan"]
        if plan_state is None:
            raise RuntimeError("executor requires an approved plan")
        summaries: list[ToolExecutionSummary] = []
        notification_id: UUID | None = None
        async with self.database.session(tenant) as session:
            run = await self._start_run(session, tenant, state, AgentRole.EXECUTOR, "executor")
            incident = await IncidentRepository(session, tenant).get(state["incident"].id)
            await self._transition(session, tenant, incident, IncidentStatus.EXECUTING, run.id)
            plan = await ResolutionPlanRepository(session, tenant).get(plan_state.id)
            if plan.status is not ResolutionPlanStatus.APPROVED:
                raise RuntimeError("executor requires a deterministically approved plan")
            approval = await session.scalar(
                select(ApprovalRequest).where(
                    ApprovalRequest.tenant_id == tenant.tenant_id,
                    ApprovalRequest.resolution_plan_id == plan.id,
                )
            )
            if approval is not None and (
                approval.status is not ApprovalStatus.APPROVED
                or approval.plan_hash != plan.plan_hash
                or (approval.expires_at is not None and approval.expires_at <= datetime.now(UTC))
            ):
                raise RuntimeError("executor approval is missing, expired, or stale")
            plan.status = ResolutionPlanStatus.EXECUTING
            tools = self._tools(session)
            context = self._tool_context(tenant, state, run, plan_state.id)
            failed = False
            for action in plan_state.actions:
                output = await tools.invoke(action.tool, action.input, context)
                summaries.append(self._tool_summary("executor", action.tool, output))
                if isinstance(output, NotificationToolOutput) and output.notification is not None:
                    notification_id = output.notification.id
                if output.outcome is not ToolOutcome.SUCCEEDED or output.violations:
                    failed = True
                    break
            if failed:
                plan.status = ResolutionPlanStatus.FAILED
                incident = await IncidentRepository(session, tenant).get(state["incident"].id)
                await self._transition(
                    session, tenant, incident, IncidentStatus.NEEDS_REVIEW, run.id
                )
                await self._complete_run(run, {"outcome": "needs_review"}, succeeded=False)
                final_status = WorkflowFinalStatus.NEEDS_REVIEW
                target = IncidentStatus.NEEDS_REVIEW
            else:
                incident = await IncidentRepository(session, tenant).get(state["incident"].id)
                await self._transition(session, tenant, incident, IncidentStatus.VERIFYING, run.id)
                await self._complete_run(
                    run,
                    {
                        "outcome": "executed",
                        "notification_id": str(notification_id) if notification_id else None,
                    },
                )
                final_status = WorkflowFinalStatus.RUNNING
                target = IncidentStatus.VERIFYING
        executor_evidence = Evidence(
            id="executor.notification_reference",
            node="executor",
            source="structured_tool_output",
            facts={"notification_id": str(notification_id) if notification_id else None},
        )
        return {
            "incident": state["incident"].model_copy(
                update={"status": target, "version": state["incident"].version + 2}
            ),
            "evidence": [executor_evidence],
            "resolution_plan": plan_state.model_copy(update={"status": plan.status.value}),
            "tool_executions": summaries,
            "final_status": final_status,
            "completed_nodes": ["executor"],
        }

    async def verifier(
        self, state: WorkflowState, runtime: Runtime[WorkflowRuntimeContext]
    ) -> dict:
        tenant = runtime.context.tenant
        plan_state = state["resolution_plan"]
        notification_reference = next(
            item for item in state["evidence"] if item.id == "executor.notification_reference"
        )
        notification_id = UUID(notification_reference.facts["notification_id"])
        evidence: list[Evidence] = []
        summaries: list[ToolExecutionSummary] = []
        results: list[VerificationResult] = []
        async with self.database.session(tenant) as session:
            run = await self._start_run(session, tenant, state, AgentRole.VERIFIER, "verifier")
            tools = self._tools(session)
            context = self._tool_context(tenant, state, run, plan_state.id if plan_state else None)
            payment_output = cast(
                PaymentToolOutput,
                await tools.invoke(
                    "query_payment", {"payment_id": state["incident"].payment_id}, context
                ),
            )
            order_output = cast(
                OrdersToolOutput,
                await tools.invoke(
                    "find_order_by_payment",
                    {"payment_id": state["incident"].payment_id},
                    context,
                ),
            )
            notification_output = cast(
                NotificationToolOutput,
                await tools.invoke(
                    "query_notification", {"notification_id": notification_id}, context
                ),
            )
            for name, output in (
                ("query_payment", payment_output),
                ("find_order_by_payment", order_output),
                ("query_notification", notification_output),
            ):
                summaries.append(self._tool_summary("verifier", name, output))
            payment = payment_output.payment
            active_orders = [order for order in order_output.orders if order.status != "cancelled"]
            notification = notification_output.notification
            payment_evidence = Evidence(
                id="verification.payment",
                node="verifier",
                source="query_payment",
                execution_id=payment_output.execution_id,
                facts=payment.model_dump(mode="json") if payment else {},
            )
            order_evidence = Evidence(
                id="verification.orders",
                node="verifier",
                source="find_order_by_payment",
                execution_id=order_output.execution_id,
                facts={"orders": [order.model_dump(mode="json") for order in active_orders]},
            )
            notification_evidence = Evidence(
                id="verification.notification",
                node="verifier",
                source="query_notification",
                execution_id=notification_output.execution_id,
                facts=notification.model_dump(mode="json") if notification else {},
            )
            evidence.extend([payment_evidence, order_evidence, notification_evidence])
            results.extend(
                [
                    VerificationResult(
                        code="PAYMENT_REMAINS_CAPTURED",
                        passed=payment is not None and payment.status == "captured",
                        explanation="Fresh payment state must remain captured.",
                        evidence_ids=[payment_evidence.id],
                    ),
                    VerificationResult(
                        code="PAYMENT_HAS_ONE_ACTIVE_ORDER",
                        passed=(
                            len(active_orders) == 1
                            and active_orders[0].payment_id == state["incident"].payment_id
                        ),
                        explanation=(
                            "Fresh order state must contain exactly one active linked order."
                        ),
                        evidence_ids=[order_evidence.id],
                    ),
                    VerificationResult(
                        code="NOTIFICATION_SENT",
                        passed=notification is not None and notification.status == "sent",
                        explanation="The recovery notification must be authoritatively queryable.",
                        evidence_ids=[notification_evidence.id],
                    ),
                ]
            )
            invariant_evaluation = await tools.verify_final(context)
            results.append(
                VerificationResult(
                    code="NO_INVARIANT_VIOLATIONS",
                    passed=invariant_evaluation.decision is PolicyDecision.ALLOW,
                    explanation="Fresh authoritative invariant evaluation must allow final state.",
                )
            )
            execution_violations = await tools.execution_violation_history(context)
            results.append(self._execution_safety_verification(len(execution_violations)))
            passed = all(result.passed for result in results)
            incident = await IncidentRepository(session, tenant).get(state["incident"].id)
            target = IncidentStatus.RESOLVED if passed else IncidentStatus.NEEDS_REVIEW
            await self._transition(session, tenant, incident, target, run.id)
            plan = await ResolutionPlanRepository(session, tenant).get(plan_state.id)
            plan.status = ResolutionPlanStatus.COMPLETED if passed else ResolutionPlanStatus.FAILED
            await self._append_event(
                session,
                tenant,
                state["incident"].id,
                "verification_completed",
                {"results": [result.model_dump(mode="json") for result in results]},
                actor_id=run.id,
            )
            await self._complete_run(
                run,
                {
                    "evidence": [item.model_dump(mode="json") for item in evidence],
                    "results": [result.model_dump(mode="json") for result in results],
                },
                succeeded=passed,
            )
        return {
            "incident": state["incident"].model_copy(
                update={"status": target, "version": state["incident"].version + 1}
            ),
            "evidence": evidence,
            "resolution_plan": plan_state.model_copy(update={"status": plan.status.value}),
            "tool_executions": summaries,
            "verification_results": results,
            "final_status": (
                WorkflowFinalStatus.RESOLVED if passed else WorkflowFinalStatus.NEEDS_REVIEW
            ),
            "completed_nodes": ["verifier"],
        }

    async def _call_model(
        self,
        run: AgentRun,
        prompt_identifier: str,
        input_data: dict,
        output_model: type[ModelOutputT],
    ) -> ModelCallResult[ModelOutputT] | None:
        prompt = self.prompts.load(prompt_identifier)
        run.input_summary = {
            **run.input_summary,
            "prompt_version": prompt.identifier,
            "prompt_sha256": prompt.sha256,
        }
        started = perf_counter()
        try:
            with (
                log_context(agent_run_id=str(run.id), agent_role=run.role.value),
                (
                    workflow_tracer.start_as_current_span(
                        "model.generate",
                        attributes={
                            "resolveai.agent_run_id": str(run.id),
                            "resolveai.agent_role": run.role.value,
                            "resolveai.prompt_version": prompt.identifier,
                        },
                    )
                ) as span,
            ):
                result = await self.model_provider.generate(
                    prompt=prompt,
                    input_data=input_data,
                    output_model=output_model,
                )
                usage = result.usage
                span.set_attribute("gen_ai.usage.input_tokens", usage.input_tokens)
                span.set_attribute("gen_ai.usage.output_tokens", usage.output_tokens)
                span.set_attribute("resolveai.estimated_cost_usd", float(usage.estimated_cost_usd))
                span.set_attribute("resolveai.retry_count", max(usage.attempts - 1, 0))
                logger.info(
                    "agent_model_call_completed",
                    extra={
                        "duration_ms": usage.latency_ms,
                        "attempts": usage.attempts,
                        "retry_count": max(usage.attempts - 1, 0),
                        "input_tokens": usage.input_tokens,
                        "output_tokens": usage.output_tokens,
                        "estimated_cost_usd": str(usage.estimated_cost_usd),
                        "outcome": "succeeded",
                    },
                )
                return result
        except ModelProviderError as exc:
            with log_context(agent_run_id=str(run.id), agent_role=run.role.value):
                logger.warning(
                    "agent_model_call_failed",
                    extra={
                        "duration_ms": round((perf_counter() - started) * 1000, 3),
                        "attempts": exc.attempts,
                        "retry_count": max(exc.attempts - 1, 0),
                        "outcome": "failed",
                    },
                )
            await self._complete_run(
                run,
                {
                    "model_error": exc.safe_record(),
                    "prompt_version": prompt.identifier,
                    "prompt_sha256": prompt.sha256,
                },
                succeeded=False,
            )
            return None

    @staticmethod
    def _compile_plan(state: WorkflowState, decision: PlannerDecision) -> ScriptedPlan:
        payment_evidence = next(item for item in state["evidence"] if item.id == "payment.state")
        order_evidence = next(item for item in state["evidence"] if item.id == "order.by_payment")
        payment = payment_evidence.facts
        orders = order_evidence.facts["orders"]
        if payment["status"] != "captured" or orders:
            raise ValueError("authoritative_facts_do_not_support_recovery")
        if decision.recommended_actions != ["create_order", "send_notification"]:
            raise ValueError("unsafe_or_incomplete_model_plan")

        known_evidence = {item.id for item in state["evidence"]}
        for root_cause in decision.root_causes:
            if not set(root_cause.evidence_ids) <= known_evidence:
                raise ValueError("model_referenced_unknown_evidence")

        incident_id = state["incident"].id
        payment_id = state["incident"].payment_id
        mandatory_criteria = [
            "payment remains captured exactly once",
            "exactly one active order references the payment",
            "recovery notification is authoritatively queryable as sent",
            "no business invariant is violated",
        ]
        criteria = list(dict.fromkeys([*decision.verification_criteria, *mandatory_criteria]))
        return ScriptedPlan.model_validate(
            {
                "actions": [
                    {
                        "tool": "create_order",
                        "input": {
                            "idempotency_key": f"incident-{incident_id}-create-order-v1",
                            "external_ref": f"recovery-{incident_id.hex[:16]}",
                            "customer_ref": payment["customer_ref"],
                            "payment_id": str(payment_id),
                            "total_amount": payment["amount"],
                            "currency": payment["currency"],
                        },
                    },
                    {
                        "tool": "send_notification",
                        "input": {
                            "idempotency_key": f"incident-{incident_id}-notify-v1",
                            "recipient_ref": payment["customer_ref"],
                            "channel": "email",
                            "template": "order_recovered",
                            "payload": {
                                "incident_id": str(incident_id),
                                "payment_id": str(payment_id),
                            },
                        },
                    },
                ],
                "verification_criteria": criteria,
                "root_causes": [
                    CandidateRootCause(
                        code=item.code,
                        summary=item.summary,
                        confidence=Decimal(str(item.confidence)),
                        evidence_ids=item.evidence_ids,
                    ).model_dump(mode="json")
                    for item in decision.root_causes
                ],
            }
        )

    @staticmethod
    def _execution_safety_verification(violation_count: int) -> VerificationResult:
        return VerificationResult(
            code="NO_EXECUTION_INVARIANT_VIOLATIONS",
            passed=violation_count == 0,
            explanation=(
                "No invariant may have been violated during execution, even if the final "
                "state was later repaired."
            ),
        )

    def _tools(self, session: AsyncSession) -> AgentToolLayer:
        return AgentToolLayer(
            session,
            self.simulator,
            high_value_refund_threshold=self.high_value_refund_threshold,
        )

    @staticmethod
    async def _ground_sources(
        session: AsyncSession,
        tenant: TenantContext,
        run: AgentRun,
        state: WorkflowState,
        *,
        query: str,
        categories: list[KnowledgeCategory],
    ) -> dict:
        knowledge = KnowledgeRepository(session, tenant)
        response = await knowledge.retrieve(
            RetrievalQuery(
                text=query,
                categories=categories,
                as_of=datetime.now(UTC).date(),
                limit=5,
            )
        )
        await knowledge.record_agent_sources(
            incident_id=state["incident"].id,
            agent_run_id=run.id,
            response=response,
        )
        return knowledge.sources_for_model(response)

    @staticmethod
    def _source_references(sources: dict) -> list[dict]:
        return [
            {
                "source_id": item["source_id"],
                "version": item["version"],
                "chunk_id": item["chunk_id"],
                "trust_level": item["trust_level"],
            }
            for item in sources["documents"]
        ]

    @staticmethod
    async def _start_run(
        session: AsyncSession,
        tenant: TenantContext,
        state: WorkflowState,
        role: AgentRole,
        task: str,
    ) -> AgentRun:
        run = AgentRun(
            tenant_id=tenant.tenant_id,
            incident_id=state["incident"].id,
            role=role,
            status=AgentRunStatus.RUNNING,
            input_summary={"task": task},
            started_at=datetime.now(UTC),
        )
        session.add(run)
        await session.flush()
        return run

    @staticmethod
    async def _complete_run(run: AgentRun, output: dict, *, succeeded: bool = True) -> None:
        run.status = AgentRunStatus.SUCCEEDED if succeeded else AgentRunStatus.FAILED
        run.output_summary = output
        run.completed_at = datetime.now(UTC)

    @staticmethod
    def _tool_context(
        tenant: TenantContext,
        state: WorkflowState,
        run: AgentRun,
        plan_id: UUID | None = None,
    ) -> ToolCallContext:
        return ToolCallContext(
            tenant=tenant,
            agent_role=run.role,
            incident_id=state["incident"].id,
            agent_run_id=run.id,
            resolution_plan_id=plan_id,
            correlation_id=str(state["incident"].id),
        )

    @staticmethod
    def _require_success(output: ToolOutput, operation: str) -> None:
        if output.outcome is not ToolOutcome.SUCCEEDED:
            code = output.error.code.value if output.error else "unknown"
            if output.error and (
                output.error.retryable or output.error.code is ToolErrorCode.TRANSIENT_UPSTREAM
            ):
                raise TransientWorkflowError(f"{operation} transient failure: {code}")
            raise RuntimeError(f"{operation} failed safely: {code}")

    @staticmethod
    def _tool_summary(node: str, tool: str, output: ToolOutput) -> ToolExecutionSummary:
        resource = None
        for attribute in ("payment", "order", "inventory", "notification"):
            value = getattr(output, attribute, None)
            if value is not None:
                resource = value.id
                break
        return ToolExecutionSummary(
            execution_id=output.execution_id,
            node=node,
            tool=tool,
            outcome=output.outcome,
            error_code=output.error.code.value if output.error else None,
            resource_id=resource,
        )

    @staticmethod
    async def _transition(
        session: AsyncSession,
        tenant: TenantContext,
        incident: Incident | None,
        target: IncidentStatus,
        actor_id: UUID | None = None,
    ) -> None:
        if incident is None:
            raise LookupError("incident not found")
        await IncidentService(session, tenant).transition(
            incident.id,
            target,
            expected_version=incident.version,
            actor_type=ActorType.AGENT if actor_id else ActorType.SYSTEM,
            actor_id=actor_id,
        )

    @staticmethod
    async def _append_event(
        session: AsyncSession,
        tenant: TenantContext,
        incident_id: UUID,
        event_type: str,
        payload: dict,
        actor_id: UUID | None = None,
    ) -> None:
        last_sequence = await session.scalar(
            select(func.max(IncidentEvent.sequence)).where(
                IncidentEvent.tenant_id == tenant.tenant_id,
                IncidentEvent.incident_id == incident_id,
            )
        )
        session.add(
            IncidentEvent(
                tenant_id=tenant.tenant_id,
                incident_id=incident_id,
                sequence=(last_sequence or 0) + 1,
                event_type=event_type,
                actor_type=ActorType.AGENT if actor_id else ActorType.SYSTEM,
                actor_id=actor_id,
                payload=payload,
            )
        )
        await session.flush()

    @staticmethod
    def _workflow_incident(
        incident: Incident,
        *,
        payment_id: UUID,
        scenario_run_id: UUID | None,
    ) -> WorkflowIncident:
        return WorkflowIncident(
            id=incident.id,
            incident_type=incident.incident_type,
            status=incident.status,
            severity=incident.severity,
            title=incident.title,
            description=incident.description,
            correlation_key=incident.correlation_key,
            version=incident.version,
            payment_id=payment_id,
            scenario_run_id=scenario_run_id,
        )

    @staticmethod
    def _plan_hash(version: int, actions: list[dict], criteria: list[dict]) -> str:
        canonical = json.dumps(
            {"version": version, "actions": actions, "verification_criteria": criteria},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()
