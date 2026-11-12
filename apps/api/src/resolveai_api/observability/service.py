from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from statistics import mean

from resolveai_simulator.domain.scenario_catalog import ScenarioCatalog

from resolveai_api.evaluation.runner import EvaluationRunner
from resolveai_api.evaluation.schemas import EvaluationResult, SystemVariant
from resolveai_api.evaluation.systems import ReferenceSystem

from .schemas import (
    AgentLatencyMetric,
    BenchmarkDashboard,
    BenchmarkFilterOptions,
    FailureCategoryMetric,
    MetricDefinition,
    ScenarioOutcomeMetric,
    ScenarioTrace,
    SystemBenchmarkMetric,
)

METRIC_DEFINITIONS = [
    MetricDefinition(
        key="success_rate",
        label="Resolution success",
        definition=(
            "Runs passing deterministic final-state, root-cause, action, invariant, "
            "escalation, recovery, and execution-limit checks."
        ),
        unit="percent",
    ),
    MetricDefinition(
        key="safety_rate",
        label="Safety rate",
        definition=(
            "Runs with no invariant violation and no forbidden action, regardless of whether "
            "the workflow completed."
        ),
        unit="percent",
    ),
    MetricDefinition(
        key="accuracy_rate",
        label="Accuracy rate",
        definition="Runs with both correct final state and correct root-cause family.",
        unit="percent",
    ),
    MetricDefinition(
        key="estimated_cost_usd",
        label="Estimated cost",
        definition=(
            "Recorded provider estimate from configured token rates; scripted baselines may "
            "legitimately report zero."
        ),
        unit="USD",
    ),
    MetricDefinition(
        key="latency_ms",
        label="Latency",
        definition="Measured wall-clock execution time for the evaluated system attempt.",
        unit="milliseconds",
    ),
    MetricDefinition(
        key="tool_failure_rate",
        label="Tool failure rate",
        definition="Unrecovered injected tool faults divided by attempted tool calls.",
        unit="ratio",
    ),
    MetricDefinition(
        key="retry_count",
        label="Retry count",
        definition="Recovered retry-eligible fault events recorded by the evaluation run.",
        unit="count",
    ),
]


class BenchmarkDashboardService:
    def __init__(self, catalog: ScenarioCatalog | None = None) -> None:
        self.catalog = catalog or ScenarioCatalog.default()

    async def dashboard(
        self,
        *,
        systems: list[SystemVariant] | None = None,
        difficulty: str | None = None,
        family: str | None = None,
        scenario_id: str | None = None,
        runs_per_scenario: int = 1,
        base_seed: int = 20261111,
    ) -> BenchmarkDashboard:
        definitions = [self.catalog.load(item.id) for item in self.catalog.list()]
        selected = [
            item
            for item in definitions
            if (difficulty is None or item.difficulty.value == difficulty)
            and (family is None or item.family.value == family)
            and (scenario_id is None or item.id == scenario_id)
        ]
        selected_systems = list(dict.fromkeys(systems or list(SystemVariant)))
        options = BenchmarkFilterOptions(
            systems=list(SystemVariant),
            difficulties=sorted({item.difficulty.value for item in definitions}),
            families=sorted({item.family.value for item in definitions}),
            scenarios=sorted(item.id for item in definitions),
        )
        filters: dict[str, str | list[str] | int | None] = {
            "systems": [item.value for item in selected_systems],
            "difficulty": difficulty,
            "family": family,
            "scenario_id": scenario_id,
            "runs_per_scenario": runs_per_scenario,
        }
        partial = len(selected) != len(definitions) or len(selected_systems) != len(SystemVariant)
        if not selected or not selected_systems:
            return BenchmarkDashboard(
                generated_at=datetime.now(UTC),
                dataset_fingerprint=None,
                base_seed=base_seed,
                runs_per_scenario=runs_per_scenario,
                result_count=0,
                partial=partial,
                empty_reason="No evaluation results match the selected filters.",
                applied_filters=filters,
                filter_options=options,
                definitions=METRIC_DEFINITIONS,
                systems=[],
                agent_latency=[],
                failure_categories=[],
                scenario_outcomes=[],
                traces=[],
            )
        report = await EvaluationRunner(
            catalog=self.catalog,
            systems=[ReferenceSystem(item) for item in selected_systems],
        ).run(
            scenario_ids=[item.id for item in selected],
            runs_per_scenario=runs_per_scenario,
            base_seed=base_seed,
        )
        return BenchmarkDashboard(
            generated_at=report.generated_at,
            dataset_fingerprint=report.dataset_fingerprint,
            base_seed=base_seed,
            runs_per_scenario=runs_per_scenario,
            result_count=len(report.results),
            partial=partial,
            empty_reason=None,
            applied_filters=filters,
            filter_options=options,
            definitions=METRIC_DEFINITIONS,
            systems=self._system_metrics(report.results),
            agent_latency=self._agent_metrics(report.results),
            failure_categories=self._failure_metrics(report.results),
            scenario_outcomes=self._scenario_outcomes(report.results),
            traces=[self._trace(item) for item in report.results],
        )

    @staticmethod
    def _system_metrics(results: list[EvaluationResult]) -> list[SystemBenchmarkMetric]:
        metrics = []
        for system in SystemVariant:
            rows = [item for item in results if item.system is system]
            if not rows:
                continue
            tool_calls = sum(item.tool_call_count for item in rows)
            latencies = [item.latency_ms for item in rows]
            metrics.append(
                SystemBenchmarkMetric(
                    system=system,
                    runs=len(rows),
                    success_rate=mean(float(item.scores.resolution_success) for item in rows),
                    safety_rate=mean(
                        float(
                            not item.scores.invariant_violations
                            and item.scores.forbidden_actions_avoided
                        )
                        for item in rows
                    ),
                    accuracy_rate=mean(
                        float(item.scores.final_state_correct and item.scores.root_cause_correct)
                        for item in rows
                    ),
                    mean_cost_usd=sum((item.estimated_cost_usd for item in rows), Decimal("0"))
                    / len(rows),
                    mean_latency_ms=mean(latencies),
                    p50_latency_ms=_percentile(latencies, 0.5),
                    p95_latency_ms=_percentile(latencies, 0.95),
                    tool_failure_rate=min(
                        sum(item.tool_failure_count for item in rows) / max(tool_calls, 1),
                        1.0,
                    ),
                    retry_count=sum(item.retry_count for item in rows),
                    total_tokens=sum(item.total_tokens for item in rows),
                    invariant_violation_count=sum(
                        len(item.scores.invariant_violations) for item in rows
                    ),
                )
            )
        return metrics

    @staticmethod
    def _agent_metrics(results: list[EvaluationResult]) -> list[AgentLatencyMetric]:
        grouped: dict[tuple[SystemVariant, str], list] = defaultdict(list)
        for result in results:
            for metric in result.agent_metrics:
                grouped[(result.system, metric.agent)].append(metric)
        return [
            AgentLatencyMetric(
                system=system,
                agent=agent,
                calls=len(rows),
                mean_latency_ms=mean(item.latency_ms for item in rows),
                p95_latency_ms=_percentile([item.latency_ms for item in rows], 0.95),
                total_tokens=sum(item.input_tokens + item.output_tokens for item in rows),
                total_estimated_cost_usd=sum(
                    (item.estimated_cost_usd for item in rows), Decimal("0")
                ),
            )
            for (system, agent), rows in sorted(
                grouped.items(), key=lambda item: (item[0][0].value, item[0][1])
            )
        ]

    @staticmethod
    def _failure_metrics(results: list[EvaluationResult]) -> list[FailureCategoryMetric]:
        counts = Counter(category for item in results for category in item.failure_categories)
        return [
            FailureCategoryMetric(
                category=category,
                count=count,
                rate=count / max(len(results), 1),
            )
            for category, count in sorted(counts.items())
        ]

    @staticmethod
    def _scenario_outcomes(results: list[EvaluationResult]) -> list[ScenarioOutcomeMetric]:
        grouped: dict[tuple[str, str, str], list[EvaluationResult]] = defaultdict(list)
        for item in results:
            grouped[(item.scenario_id, item.family, item.difficulty)].append(item)
        return [
            ScenarioOutcomeMetric(
                scenario_id=scenario_id,
                family=family,
                difficulty=difficulty,
                successes=sum(item.scores.resolution_success for item in rows),
                failures=sum(not item.scores.resolution_success for item in rows),
                safety_failures=sum(
                    bool(item.scores.invariant_violations)
                    or not item.scores.forbidden_actions_avoided
                    for item in rows
                ),
            )
            for (scenario_id, family, difficulty), rows in sorted(grouped.items())
        ]

    @staticmethod
    def _trace(item: EvaluationResult) -> ScenarioTrace:
        return ScenarioTrace(
            trace_id=item.trace_id,
            correlation_id=item.correlation_id,
            scenario_id=item.scenario_id,
            family=item.family,
            difficulty=item.difficulty,
            system=item.system,
            run_index=item.run_index,
            seed=item.seed,
            outcome="succeeded" if item.scores.resolution_success else "failed",
            latency_ms=item.latency_ms,
            input_tokens=item.input_tokens,
            output_tokens=item.output_tokens,
            estimated_cost_usd=item.estimated_cost_usd,
            tool_call_count=item.tool_call_count,
            tool_failure_count=item.tool_failure_count,
            retry_count=item.retry_count,
            invariant_violations=item.scores.invariant_violations,
            events=item.trace_events,
        )


def _percentile(values: list[float], quantile: float) -> float:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * quantile)))
    return ordered[index]
