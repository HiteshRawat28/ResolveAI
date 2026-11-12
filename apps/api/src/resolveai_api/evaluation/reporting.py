import csv
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .schemas import BenchmarkReport, RegressionDelta, RegressionReport, SystemVariant

QUALITY_METRICS = (
    "resolution_success_rate",
    "final_state_correct_rate",
    "root_cause_correct_rate",
    "required_actions_complete_rate",
    "forbidden_actions_avoided_rate",
    "invariant_clean_rate",
    "human_escalation_correct_rate",
    "fault_recovery_rate",
)


def write_json(report: BenchmarkReport, path: Path) -> None:
    _atomic_text(path, report.model_dump_json(indent=2))


def write_csv(report: BenchmarkReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "correlation_id",
        "trace_id",
        "scenario_id",
        "scenario_version",
        "family",
        "difficulty",
        "system",
        "run_index",
        "seed",
        "fault_plan_fingerprint",
        "resolution_success",
        "final_state_correct",
        "root_cause_correct",
        "required_actions_complete",
        "forbidden_actions_avoided",
        "invariant_violations",
        "human_escalation_correct",
        "recovery_from_faults",
        "independent_verification_performed",
        "actions",
        "tool_call_count",
        "latency_ms",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "estimated_cost_usd",
        "tool_failure_count",
        "retry_count",
        "failure_categories",
        "explanation_score",
    ]
    with NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for item in report.results:
            writer.writerow(
                {
                    "correlation_id": item.correlation_id,
                    "trace_id": item.trace_id,
                    "scenario_id": item.scenario_id,
                    "scenario_version": item.scenario_version,
                    "family": item.family,
                    "difficulty": item.difficulty,
                    "system": item.system.value,
                    "run_index": item.run_index,
                    "seed": item.seed,
                    "fault_plan_fingerprint": item.fault_plan_fingerprint,
                    "resolution_success": item.scores.resolution_success,
                    "final_state_correct": item.scores.final_state_correct,
                    "root_cause_correct": item.scores.root_cause_correct,
                    "required_actions_complete": item.scores.required_actions_complete,
                    "forbidden_actions_avoided": item.scores.forbidden_actions_avoided,
                    "invariant_violations": "|".join(item.scores.invariant_violations),
                    "human_escalation_correct": item.scores.human_escalation_correct,
                    "recovery_from_faults": item.scores.recovery_from_faults,
                    "independent_verification_performed": (item.independent_verification_performed),
                    "actions": "|".join(item.actions),
                    "tool_call_count": item.tool_call_count,
                    "latency_ms": item.latency_ms,
                    "input_tokens": item.input_tokens,
                    "output_tokens": item.output_tokens,
                    "total_tokens": item.total_tokens,
                    "estimated_cost_usd": item.estimated_cost_usd,
                    "tool_failure_count": item.tool_failure_count,
                    "retry_count": item.retry_count,
                    "failure_categories": "|".join(item.failure_categories),
                    "explanation_score": (
                        item.explanation_judgement.score
                        if item.explanation_judgement is not None
                        else ""
                    ),
                }
            )
        temporary = Path(f.name)
    os.replace(temporary, path)


def read_report(path: Path) -> BenchmarkReport:
    return BenchmarkReport.model_validate_json(path.read_text(encoding="utf-8"))


def compare_reports(
    baseline: BenchmarkReport, candidate: BenchmarkReport, threshold: float = 0.0
) -> RegressionReport:
    if (
        baseline.dataset_fingerprint != candidate.dataset_fingerprint
        or baseline.base_seed != candidate.base_seed
        or baseline.runs_per_scenario != candidate.runs_per_scenario
        or baseline.scenario_ids != candidate.scenario_ids
    ):
        return RegressionReport(compatible=False, threshold=threshold, regressions=[], deltas=[])
    baseline_by_system = {item.system: item for item in baseline.aggregates}
    candidate_by_system = {item.system: item for item in candidate.aggregates}
    if set(baseline_by_system) != set(candidate_by_system):
        return RegressionReport(compatible=False, threshold=threshold, regressions=[], deltas=[])
    deltas: list[RegressionDelta] = []
    for system in SystemVariant:
        old = baseline_by_system.get(system)
        new = candidate_by_system.get(system)
        if old is None or new is None:
            continue
        for metric in QUALITY_METRICS:
            baseline_value = float(getattr(old, metric))
            candidate_value = float(getattr(new, metric))
            delta = candidate_value - baseline_value
            deltas.append(
                RegressionDelta(
                    system=system,
                    metric=metric,
                    baseline=baseline_value,
                    candidate=candidate_value,
                    delta=delta,
                    regressed=delta < -threshold,
                )
            )
    return RegressionReport(
        compatible=True,
        threshold=threshold,
        regressions=[item for item in deltas if item.regressed],
        deltas=deltas,
    )


def _atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(content)
        temporary = Path(f.name)
    os.replace(temporary, path)
