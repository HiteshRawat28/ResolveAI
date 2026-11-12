import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from resolveai_api.db.repositories import IncidentRepository
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import ActorType, IncidentStatus, WorkflowRunStatus
from resolveai_api.domain.models import IncidentEvent, WorkflowRun
from resolveai_api.security.context import TenantContext

from .checkpoints import tenant_checkpointer
from .service import ResolutionWorkflow, WorkflowRuntimeContext

TERMINAL_RUN_STATUSES = {
    WorkflowRunStatus.CANCELLED,
    WorkflowRunStatus.SUCCEEDED,
    WorkflowRunStatus.TIMED_OUT,
    WorkflowRunStatus.DEAD_LETTER,
}


class SimulatedWorkerTermination(RuntimeError):
    """Test seam representing process loss after a durable checkpoint."""


class DurableWorkflowCoordinator:
    def __init__(
        self,
        database: TenantDatabase,
        workflow: ResolutionWorkflow,
        *,
        database_url: str,
        timeout_seconds: float = 120,
        max_attempts: int = 3,
        lease_seconds: float = 15,
    ) -> None:
        self.database = database
        self.workflow = workflow
        self.database_url = database_url
        self.timeout_seconds = timeout_seconds
        self.workflow_timeout = timedelta(seconds=timeout_seconds)
        self.max_attempts = max_attempts
        self.lease_seconds = lease_seconds
        self.worker_id = f"api-{uuid4()}"
        self._active_runs: set[tuple[UUID, UUID]] = set()

    async def create_run(
        self,
        context: TenantContext,
        *,
        incident_id: UUID,
        payment_id: UUID,
        scenario_run_id: UUID | None,
    ) -> WorkflowRun:
        run_id = uuid4()
        now = datetime.now(UTC)
        run = WorkflowRun(
            id=run_id,
            tenant_id=context.tenant_id,
            incident_id=incident_id,
            actor_id=context.actor_id,
            actor_role=context.role,
            thread_id=f"{context.tenant_id}:{run_id}",
            status=WorkflowRunStatus.PENDING,
            payment_id=payment_id,
            scenario_run_id=scenario_run_id,
            deadline_at=now + timedelta(seconds=self.timeout_seconds),
            max_attempts=self.max_attempts,
        )
        async with self.database.session(context) as session:
            session.add(run)
            await session.flush()
            await self._event(
                session,
                context,
                incident_id,
                "workflow_queued",
                {"workflow_run_id": str(run.id), "deadline_at": run.deadline_at.isoformat()},
            )
        return run

    async def get_run(self, context: TenantContext, incident_id: UUID) -> WorkflowRun | None:
        async with self.database.session(context) as session:
            return await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    WorkflowRun.incident_id == incident_id,
                )
            )

    async def recoverable_run_ids(self, context: TenantContext) -> list[UUID]:
        now = datetime.now(UTC)
        async with self.database.session(context) as session:
            runs = await session.scalars(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    (
                        (WorkflowRun.status == WorkflowRunStatus.PENDING)
                        | (WorkflowRun.status == WorkflowRunStatus.CANCEL_REQUESTED)
                        | (
                            (WorkflowRun.status == WorkflowRunStatus.RUNNING)
                            & (WorkflowRun.lease_expires_at < now)
                        )
                    ),
                )
            )
            return [run.id for run in runs]

    async def execute(
        self,
        context: TenantContext,
        run_id: UUID,
        *,
        stop_after_node: str | None = None,
        force_takeover: bool = False,
    ) -> None:
        stored = await self.get_by_id(context, run_id)
        if stored is None:
            return
        context = TenantContext(
            tenant_id=context.tenant_id,
            actor_id=stored.actor_id,
            role=stored.actor_role,
        )
        active_key = (context.tenant_id, run_id)
        if active_key in self._active_runs:
            return
        self._active_runs.add(active_key)
        try:
            await self._execute_claimed(
                context,
                run_id,
                stop_after_node=stop_after_node,
                force_takeover=force_takeover,
            )
        finally:
            self._active_runs.discard(active_key)

    async def _execute_claimed(
        self,
        context: TenantContext,
        run_id: UUID,
        *,
        stop_after_node: str | None,
        force_takeover: bool,
    ) -> None:
        requested = await self.get_by_id(context, run_id)
        if requested and requested.status is WorkflowRunStatus.CANCEL_REQUESTED:
            await self._terminal(context, run_id, WorkflowRunStatus.CANCELLED)
            return
        run = await self._claim(context, run_id, force_takeover=force_takeover)
        if run is None:
            return
        config = {"configurable": {"thread_id": run.thread_id}}
        try:
            async with tenant_checkpointer(
                self.database_url, str(context.tenant_id), str(context.actor_id)
            ) as saver:
                graph = self.workflow.compile(saver, interrupt_after="*")
                snapshot = await graph.aget_state(config)
                graph_input: Any = None
                if not snapshot.values:
                    graph_input = await self.workflow.initial_state(
                        context,
                        incident_id=run.incident_id,
                        payment_id=run.payment_id,
                        scenario_run_id=run.scenario_run_id,
                    )
                while True:
                    control = await self.get_by_id(context, run_id)
                    if control is None or control.status in TERMINAL_RUN_STATUSES:
                        return
                    if control.status is WorkflowRunStatus.PAUSED:
                        await self._release(context, run_id)
                        return
                    if control.status is WorkflowRunStatus.CANCEL_REQUESTED:
                        await self._terminal(context, run_id, WorkflowRunStatus.CANCELLED)
                        return
                    remaining = (control.deadline_at - datetime.now(UTC)).total_seconds()
                    if remaining <= 0:
                        await self._terminal(context, run_id, WorkflowRunStatus.TIMED_OUT)
                        return
                    previous_completed = set(snapshot.values.get("completed_nodes", []))
                    async with asyncio.timeout(remaining):
                        result = await graph.ainvoke(
                            graph_input,
                            config,
                            context=WorkflowRuntimeContext(tenant=context, workflow_run_id=run_id),
                            durability="sync",
                        )
                    graph_input = None
                    snapshot = await graph.aget_state(config)
                    completed = result.get("completed_nodes", [])
                    newly_completed = sorted(set(completed) - previous_completed)
                    current_node = ",".join(newly_completed) if newly_completed else None
                    checkpoint_id = snapshot.config.get("configurable", {}).get("checkpoint_id")
                    await self._checkpointed(
                        context,
                        run_id,
                        current_node=current_node,
                        next_nodes=list(snapshot.next),
                        checkpoint_id=checkpoint_id,
                    )
                    if await self._pause_if_approval_pending(context, run_id):
                        return
                    if stop_after_node and stop_after_node in newly_completed:
                        raise SimulatedWorkerTermination(stop_after_node)
                    if not snapshot.next:
                        await self._terminal(context, run_id, WorkflowRunStatus.SUCCEEDED)
                        return
        except SimulatedWorkerTermination:
            raise
        except asyncio.CancelledError:
            await self._release(context, run_id, pending=True)
            raise
        except TimeoutError:
            await self._terminal(context, run_id, WorkflowRunStatus.TIMED_OUT)
        except Exception as exc:
            await self._dead_letter(context, run_id, type(exc).__name__)

    async def get_by_id(self, context: TenantContext, run_id: UUID) -> WorkflowRun | None:
        async with self.database.session(context) as session:
            return await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    WorkflowRun.id == run_id,
                )
            )

    async def pause(self, context: TenantContext, incident_id: UUID) -> WorkflowRun:
        return await self._request(context, incident_id, WorkflowRunStatus.PAUSED)

    async def resume(self, context: TenantContext, incident_id: UUID) -> WorkflowRun:
        return await self._request(context, incident_id, WorkflowRunStatus.PENDING)

    async def cancel(self, context: TenantContext, incident_id: UUID) -> WorkflowRun:
        return await self._request(context, incident_id, WorkflowRunStatus.CANCEL_REQUESTED)

    async def checkpoints(self, context: TenantContext, incident_id: UUID) -> list[dict[str, Any]]:
        run = await self.get_run(context, incident_id)
        if run is None:
            raise LookupError("workflow run not found")
        config = {"configurable": {"thread_id": run.thread_id}}
        records: list[dict[str, Any]] = []
        async with tenant_checkpointer(
            self.database_url, str(context.tenant_id), str(context.actor_id)
        ) as saver:
            async for item in saver.alist(config, limit=100):
                configurable = item.config.get("configurable", {})
                records.append(
                    {
                        "checkpoint_id": configurable.get("checkpoint_id"),
                        "created_at": item.checkpoint.get("ts"),
                        "step": (item.metadata or {}).get("step"),
                        "source": (item.metadata or {}).get("source"),
                    }
                )
        return records

    async def replay(
        self, context: TenantContext, incident_id: UUID, checkpoint_id: str
    ) -> dict[str, Any]:
        run = await self.get_run(context, incident_id)
        if run is None:
            raise LookupError("workflow run not found")
        config = {"configurable": {"thread_id": run.thread_id, "checkpoint_id": checkpoint_id}}
        async with tenant_checkpointer(
            self.database_url, str(context.tenant_id), str(context.actor_id)
        ) as saver:
            graph = self.workflow.compile(saver, interrupt_after="*")
            snapshot = await graph.aget_state(config)
        if not snapshot.values:
            raise LookupError("checkpoint not found")
        async with self.database.session(context) as session:
            stored = await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    WorkflowRun.id == run.id,
                )
            )
            stored.replay_count += 1
            await self._event(
                session,
                context,
                incident_id,
                "workflow_checkpoint_replayed",
                {"checkpoint_id": checkpoint_id, "mode": "read_only"},
            )
        return {
            "checkpoint_id": checkpoint_id,
            "next_nodes": list(snapshot.next),
            "state": jsonable_encoder(snapshot.values),
            "mode": "read_only",
        }

    async def _claim(
        self, context: TenantContext, run_id: UUID, *, force_takeover: bool
    ) -> WorkflowRun | None:
        now = datetime.now(UTC)
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun)
                .where(WorkflowRun.tenant_id == context.tenant_id, WorkflowRun.id == run_id)
                .with_for_update()
            )
            if (
                run is None
                or run.status in TERMINAL_RUN_STATUSES
                or run.status is WorkflowRunStatus.PAUSED
            ):
                return None
            if run.attempt_count >= run.max_attempts:
                run.status = WorkflowRunStatus.DEAD_LETTER
                run.last_error_code = "workflow_attempts_exhausted"
                run.completed_at = now
                run.lease_owner = None
                run.lease_expires_at = None
                incident = await IncidentRepository(session, context).get(
                    run.incident_id, for_update=True
                )
                if incident and incident.status not in {
                    IncidentStatus.RESOLVED,
                    IncidentStatus.FAILED,
                    IncidentStatus.NEEDS_REVIEW,
                }:
                    incident.status = IncidentStatus.FAILED
                    incident.version += 1
                await self._event(
                    session,
                    context,
                    run.incident_id,
                    "workflow_dead_letter",
                    {
                        "workflow_run_id": str(run.id),
                        "error_code": "workflow_attempts_exhausted",
                    },
                )
                return None
            lease_active = run.lease_expires_at is not None and run.lease_expires_at > now
            if lease_active and run.lease_owner != self.worker_id and not force_takeover:
                return None
            run.status = WorkflowRunStatus.RUNNING
            run.lease_owner = self.worker_id
            run.lease_expires_at = now + timedelta(seconds=self.lease_seconds)
            run.attempt_count += 1
            await session.flush()
            return run

    async def _checkpointed(
        self,
        context: TenantContext,
        run_id: UUID,
        *,
        current_node: str | None,
        next_nodes: list[str],
        checkpoint_id: str | None,
    ) -> None:
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id, WorkflowRun.id == run_id
                )
            )
            run.current_node = current_node
            run.next_nodes = next_nodes
            run.checkpoint_id = checkpoint_id
            run.lease_expires_at = datetime.now(UTC) + timedelta(seconds=self.lease_seconds)

    async def _pause_if_approval_pending(self, context: TenantContext, run_id: UUID) -> bool:
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun)
                .where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    WorkflowRun.id == run_id,
                )
                .with_for_update()
            )
            if run is None:
                return False
            incident = await IncidentRepository(session, context).get(run.incident_id)
            if incident is None or incident.status is not IncidentStatus.AWAITING_APPROVAL:
                return False
            run.status = WorkflowRunStatus.PAUSED
            run.paused_at = datetime.now(UTC)
            run.lease_owner = None
            run.lease_expires_at = None
            return True

    async def _request(
        self, context: TenantContext, incident_id: UUID, status: WorkflowRunStatus
    ) -> WorkflowRun:
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun)
                .where(
                    WorkflowRun.tenant_id == context.tenant_id,
                    WorkflowRun.incident_id == incident_id,
                )
                .with_for_update()
            )
            if run is None:
                raise LookupError("workflow run not found")
            if run.status in TERMINAL_RUN_STATUSES:
                raise ValueError("terminal workflow cannot be controlled")
            run.status = status
            run.paused_at = datetime.now(UTC) if status is WorkflowRunStatus.PAUSED else None
            if status is WorkflowRunStatus.PENDING:
                run.lease_owner = None
                run.lease_expires_at = None
                run.deadline_at = datetime.now(UTC) + self.workflow_timeout
            await self._event(
                session,
                context,
                incident_id,
                f"workflow_{status.value}",
                {"workflow_run_id": str(run.id)},
            )
            return run

    async def _release(
        self, context: TenantContext, run_id: UUID, *, pending: bool = False
    ) -> None:
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id, WorkflowRun.id == run_id
                )
            )
            if run and run.status not in TERMINAL_RUN_STATUSES:
                if pending:
                    run.status = WorkflowRunStatus.PENDING
                run.lease_owner = None
                run.lease_expires_at = None

    async def _terminal(
        self, context: TenantContext, run_id: UUID, status: WorkflowRunStatus
    ) -> None:
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id, WorkflowRun.id == run_id
                )
            )
            if run is None:
                return
            run.status = status
            run.completed_at = datetime.now(UTC)
            run.lease_owner = None
            run.lease_expires_at = None
            if status in {WorkflowRunStatus.CANCELLED, WorkflowRunStatus.TIMED_OUT}:
                incident = await IncidentRepository(session, context).get(
                    run.incident_id, for_update=True
                )
                if incident and incident.status not in {
                    IncidentStatus.RESOLVED,
                    IncidentStatus.FAILED,
                    IncidentStatus.NEEDS_REVIEW,
                }:
                    incident.status = IncidentStatus.NEEDS_REVIEW
                    incident.version += 1
            await self._event(
                session,
                context,
                run.incident_id,
                f"workflow_{status.value}",
                {"workflow_run_id": str(run.id), "checkpoint_id": run.checkpoint_id},
            )

    async def _dead_letter(self, context: TenantContext, run_id: UUID, code: str) -> None:
        async with self.database.session(context) as session:
            run = await session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == context.tenant_id, WorkflowRun.id == run_id
                )
            )
            if run is None:
                return
            run.status = WorkflowRunStatus.DEAD_LETTER
            run.last_error_code = code
            run.completed_at = datetime.now(UTC)
            run.lease_owner = None
            run.lease_expires_at = None
            incident = await IncidentRepository(session, context).get(
                run.incident_id, for_update=True
            )
            if incident and incident.status not in {
                IncidentStatus.RESOLVED,
                IncidentStatus.FAILED,
                IncidentStatus.NEEDS_REVIEW,
            }:
                incident.status = IncidentStatus.FAILED
                incident.version += 1
            await self._event(
                session,
                context,
                run.incident_id,
                "workflow_dead_letter",
                {"workflow_run_id": str(run.id), "error_code": code},
            )

    @staticmethod
    async def _event(session, context, incident_id: UUID, event_type: str, payload: dict) -> None:
        sequence = await session.scalar(
            select(func.max(IncidentEvent.sequence)).where(
                IncidentEvent.tenant_id == context.tenant_id,
                IncidentEvent.incident_id == incident_id,
            )
        )
        session.add(
            IncidentEvent(
                tenant_id=context.tenant_id,
                incident_id=incident_id,
                sequence=(sequence or 0) + 1,
                event_type=event_type,
                actor_type=ActorType.SYSTEM,
                payload=payload,
            )
        )
