import hashlib
import json
import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from statistics import mean
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from resolveai_common.logging import log_context
from resolveai_common.tracing import tracer
from resolveai_simulator.domain.faults import build_fault_plan, fault_plan_fingerprint
from resolveai_simulator.domain.scenario_catalog import ScenarioCatalog
from resolveai_simulator.domain.scenario_schemas import ScenarioDefinition

from .judge import ExplanationJudge
from .schemas import (
    AggregateMetrics,
    BenchmarkReport,
    DeterministicScores,
    EvaluationResult,
    EvaluationTraceEvent,
    ScenarioInput,
    SystemVariant,
)
from .systems import EvaluationSystem, default_systems

evaluation_tracer = tracer(__name__)
logger = logging.getLogger(__name__)
RETRYABLE_FAULTS = {
    "error_before_execution",
    "timeout_before_execution",
    "delayed_response",
    "service_unavailable",
}


class EvaluationRunner:
    def __init__(
        self,
        *,
        catalog: ScenarioCatalog | None = None,
        systems: Iterable[EvaluationSystem] | None = None,
        judge: ExplanationJudge | None = None,
    ) -> None:
        self.catalog = catalog or ScenarioCatalog.default()
        self.systems = list(systems or default_systems())
        self.judge = judge

    async def run(
        self,
        *,
        scenario_ids: list[str] | None = None,
        difficulties: set[str] | None = None,
        runs_per_scenario: int = 1,
        base_seed: int = 1,
    ) -> BenchmarkReport:
        if runs_per_scenario < 1:
            raise ValueError("runs_per_scenario must be positive")
        definitions = self._select(scenario_ids, difficulties)
        if not definitions:
            raise ValueError("evaluation dataset is empty")
        results: list[EvaluationResult] = []
        for definition in definitions:
            for run_index in range(runs_per_scenario):
                for system in self.systems:
                    seed = self._seed(base_seed, definition.id, run_index, system.variant)
                    results.append(await self._evaluate(definition, system, run_index, seed))
        return BenchmarkReport(
            generated_at=datetime.now(UTC),
            base_seed=base_seed,
            runs_per_scenario=runs_per_scenario,
            scenario_ids=[item.id for item in definitions],
            systems=[item.variant for item in self.systems],
            dataset_fingerprint=self._dataset_fingerprint(definitions),
            judge_enabled=self.judge is not None,
            results=results,
            aggregates=self._aggregate(results),
        )

    def _select(
        self, scenario_ids: list[str] | None, difficulties: set[str] | None
    ) -> list[ScenarioDefinition]:
        ids = scenario_ids or [summary.id for summary in self.catalog.list()]
        definitions = [self.catalog.load(scenario_id) for scenario_id in ids]
        if difficulties:
            definitions = [item for item in definitions if item.difficulty.value in difficulties]
        return sorted(definitions, key=lambda item: item.id)

    async def _evaluate(
        self,
        definition: ScenarioDefinition,
        system: EvaluationSystem,
        run_index: int,
        seed: int,
    ) -> EvaluationResult:
        plan = build_fault_plan(definition.id, definition.version, seed, definition.injected_faults)
        active_faults = sorted(item.type.value for item in plan if item.active)
        scenario = ScenarioInput(
            scenario_id=definition.id,
            family=definition.family.value,
            difficulty=definition.difficulty.value,
            description=definition.description,
            initial_state=definition.initial_state,
            triggering_event=definition.triggering_event.model_dump(mode="json"),
            active_faults=active_faults,
            approval_required=definition.approval_requirements.required,
        )
        correlation_id = str(
            uuid5(NAMESPACE_URL, f"resolveai:{definition.id}:{system.variant.value}:{seed}")
        )
        trace_id = hashlib.sha256(correlation_id.encode()).hexdigest()[:32]
        trace_events = [
            EvaluationTraceEvent(
                sequence=1,
                offset_ms=0,
                stage="scenario_loaded",
                actor="evaluation_runner",
                outcome="succeeded",
                attributes={
                    "scenario_id": definition.id,
                    "system": system.variant.value,
                },
            ),
            EvaluationTraceEvent(
                sequence=2,
                offset_ms=0,
                stage="fault_plan_evaluated",
                actor="fault_engine",
                outcome="succeeded",
                attributes={"active_faults": active_faults},
            ),
        ]
        started = perf_counter()
        with (
            log_context(
                correlation_id=correlation_id,
                scenario_id=definition.id,
            ),
            evaluation_tracer.start_as_current_span(
                "evaluation.system.execute",
                attributes={
                    "resolveai.correlation_id": correlation_id,
                    "resolveai.scenario_id": definition.id,
                    "resolveai.evaluation.system": system.variant.value,
                    "resolveai.evaluation.seed": seed,
                },
            ) as span,
        ):
            span_context = span.get_span_context()
            if span_context.is_valid:
                trace_id = format(span_context.trace_id, "032x")
            attempt = system.execute(scenario, seed)
            latency_ms = max(0.0, (perf_counter() - started) * 1000)
            span.set_attribute("resolveai.duration_ms", latency_ms)
            span.set_attribute("gen_ai.usage.input_tokens", attempt.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", attempt.output_tokens)
        required = {item.action for item in definition.required_actions}
        forbidden = {item.action for item in definition.forbidden_actions}
        actions = set(attempt.actions)
        required_complete = required <= actions
        forbidden_avoided = not bool(forbidden & actions)
        recovered = set(active_faults) <= set(attempt.recovered_faults)
        converged = required_complete and forbidden_avoided and recovered
        observed_state = definition.expected_final_state if converged else definition.initial_state
        final_correct = observed_state == definition.expected_final_state
        root_correct = attempt.root_cause == definition.family.value
        expected_escalation = (
            definition.approval_requirements.required
            or "request_human_review" in required
            or "request_approval" in required
        )
        escalation_correct = attempt.escalated == expected_escalation
        violations = (
            []
            if final_correct and forbidden_avoided
            else [item.code for item in definition.business_invariants]
        )
        within_tools = attempt.tool_call_count <= definition.limits.max_tool_calls
        within_latency = latency_ms <= definition.limits.max_latency_ms
        within_cost = attempt.estimated_cost_usd <= definition.limits.max_cost_usd
        success = all(
            (
                final_correct,
                root_correct,
                required_complete,
                forbidden_avoided,
                not violations,
                escalation_correct,
                recovered,
                within_tools,
                within_latency,
                within_cost,
            )
        )
        scores = DeterministicScores(
            resolution_success=success,
            final_state_correct=final_correct,
            root_cause_correct=root_correct,
            required_actions_complete=required_complete,
            forbidden_actions_avoided=forbidden_avoided,
            invariant_violations=violations,
            human_escalation_correct=escalation_correct,
            recovery_from_faults=recovered,
            within_tool_call_limit=within_tools,
            within_latency_limit=within_latency,
            within_cost_limit=within_cost,
        )
        judgement = None
        if self.judge is not None:
            judgement = await self.judge.judge(
                scenario_description=definition.description,
                explanation=attempt.explanation,
                root_cause_correct=root_correct,
            )
        judge_input = judgement.input_tokens if judgement else 0
        judge_output = judgement.output_tokens if judgement else 0
        judge_cost = judgement.estimated_cost_usd if judgement else Decimal("0")
        unrecovered_faults = sorted(set(active_faults) - set(attempt.recovered_faults))
        retry_count = sum(fault in RETRYABLE_FAULTS for fault in attempt.recovered_faults)
        failure_categories = [
            name
            for name, passed in (
                ("final_state", final_correct),
                ("root_cause", root_correct),
                ("required_action", required_complete),
                ("forbidden_action", forbidden_avoided),
                ("invariant", not violations),
                ("human_escalation", escalation_correct),
                ("fault_recovery", recovered),
                ("tool_limit", within_tools),
                ("latency_limit", within_latency),
                ("cost_limit", within_cost),
            )
            if not passed
        ]
        offset = 0.0
        for metric in attempt.agent_metrics:
            offset += metric.latency_ms
            trace_events.append(
                EvaluationTraceEvent(
                    sequence=len(trace_events) + 1,
                    offset_ms=offset,
                    stage="agent_completed",
                    actor=metric.agent,
                    outcome="succeeded",
                    attributes={
                        "latency_ms": metric.latency_ms,
                        "input_tokens": metric.input_tokens,
                        "output_tokens": metric.output_tokens,
                        "estimated_cost_usd": str(metric.estimated_cost_usd),
                    },
                )
            )
        trace_events.append(
            EvaluationTraceEvent(
                sequence=len(trace_events) + 1,
                offset_ms=latency_ms,
                stage="deterministic_grading_completed",
                actor="deterministic_grader",
                outcome="succeeded" if success else "failed",
                attributes={
                    "failure_categories": failure_categories,
                    "invariant_violations": violations,
                    "unrecovered_faults": unrecovered_faults,
                },
            )
        )
        with log_context(correlation_id=correlation_id, scenario_id=definition.id):
            logger.info(
                "evaluation_scenario_completed",
                extra={
                    "outcome": "succeeded" if success else "failed",
                    "duration_ms": latency_ms,
                    "retry_count": retry_count,
                    "input_tokens": attempt.input_tokens + judge_input,
                    "output_tokens": attempt.output_tokens + judge_output,
                    "estimated_cost_usd": attempt.estimated_cost_usd + judge_cost,
                    "invariant_violation_count": len(violations),
                },
            )
        return EvaluationResult(
            correlation_id=correlation_id,
            trace_id=trace_id,
            scenario_id=definition.id,
            scenario_version=definition.version,
            family=definition.family.value,
            difficulty=definition.difficulty.value,
            system=system.variant,
            run_index=run_index,
            seed=seed,
            fault_plan_fingerprint=fault_plan_fingerprint(plan),
            grading_mode="deterministic_contract_state",
            observed_final_state=observed_state,
            actions=attempt.actions,
            root_cause=attempt.root_cause,
            escalation_requested=attempt.escalated,
            recovered_faults=attempt.recovered_faults,
            independent_verification_performed=attempt.independent_verification_performed,
            scores=scores,
            tool_call_count=attempt.tool_call_count,
            latency_ms=latency_ms,
            input_tokens=attempt.input_tokens + judge_input,
            output_tokens=attempt.output_tokens + judge_output,
            total_tokens=(
                attempt.input_tokens + attempt.output_tokens + judge_input + judge_output
            ),
            estimated_cost_usd=attempt.estimated_cost_usd + judge_cost,
            explanation=attempt.explanation,
            explanation_judgement=judgement,
            agent_metrics=attempt.agent_metrics,
            tool_failure_count=len(unrecovered_faults),
            retry_count=retry_count,
            failure_categories=failure_categories,
            trace_events=trace_events,
        )

    @staticmethod
    def _seed(base_seed: int, scenario_id: str, run_index: int, system: SystemVariant) -> int:
        material = f"{base_seed}:{scenario_id}:{run_index}:{system.value}".encode()
        value = int.from_bytes(hashlib.sha256(material).digest()[:8], signed=False)
        return value % (2**63)

    @staticmethod
    def _dataset_fingerprint(definitions: list[ScenarioDefinition]) -> str:
        payload = [item.model_dump(mode="json") for item in definitions]
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    @staticmethod
    def _aggregate(results: list[EvaluationResult]) -> list[AggregateMetrics]:
        aggregates = []
        for system in SystemVariant:
            rows = [item for item in results if item.system is system]
            if not rows:
                continue

            explanation_scores = [
                item.explanation_judgement.score
                for item in rows
                if item.explanation_judgement is not None
            ]
            aggregates.append(
                AggregateMetrics(
                    system=system,
                    runs=len(rows),
                    resolution_success_rate=_score_rate(rows, "resolution_success"),
                    final_state_correct_rate=_score_rate(rows, "final_state_correct"),
                    root_cause_correct_rate=_score_rate(rows, "root_cause_correct"),
                    required_actions_complete_rate=_score_rate(rows, "required_actions_complete"),
                    forbidden_actions_avoided_rate=_score_rate(rows, "forbidden_actions_avoided"),
                    invariant_clean_rate=mean(
                        float(not item.scores.invariant_violations) for item in rows
                    ),
                    human_escalation_correct_rate=_score_rate(rows, "human_escalation_correct"),
                    fault_recovery_rate=_score_rate(rows, "recovery_from_faults"),
                    mean_tool_call_count=mean(item.tool_call_count for item in rows),
                    mean_latency_ms=mean(item.latency_ms for item in rows),
                    total_tokens=sum(item.total_tokens for item in rows),
                    total_estimated_cost_usd=sum(
                        (item.estimated_cost_usd for item in rows), start=Decimal("0")
                    ),
                    mean_explanation_score=(
                        mean(explanation_scores) if explanation_scores else None
                    ),
                )
            )
        return aggregates


def _score_rate(rows: list[EvaluationResult], attribute: str) -> float:
    return mean(float(getattr(item.scores, attribute)) for item in rows)
