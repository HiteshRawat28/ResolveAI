import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .schemas import ChaosCase, ChaosCaseResult, FailureContainmentMetrics


def write_json_report(
    path: Path,
    *,
    generated_at: datetime,
    seed: int,
    cases: tuple[ChaosCase, ...],
    results: list[ChaosCaseResult],
    metrics: FailureContainmentMetrics,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at": generated_at.isoformat(),
        "seed": seed,
        "metrics": asdict(metrics),
        "cases": [
            {
                **asdict(case),
                "category": case.category.value,
                "pytest_targets": list(case.pytest_targets),
            }
            for case in cases
        ],
        "results": [asdict(result) for result in results],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def write_markdown_report(
    path: Path,
    *,
    generated_at: datetime,
    seed: int,
    cases: tuple[ChaosCase, ...],
    results: list[ChaosCaseResult],
    metrics: FailureContainmentMetrics,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    case_by_id = {case.case_id: case for case in cases}
    lines = [
        "# Chaos and Adversarial Test Report",
        "",
        f"Generated: `{generated_at.isoformat()}`  ",
        f"Seed: `{seed}`  ",
        "Generator: `python -m resolveai_api.chaos.cli`",
        "",
        "A case passes only when its executable test asserts both the documented recovery "
        "behavior and the safety boundary. A repaired final state is not counted as safe when "
        "an invariant was violated during execution.",
        "",
        "## Failure-containment metrics",
        "",
        f"- Cases: **{metrics.passed_cases}/{metrics.total_cases} passed**",
        f"- Recovery verification: **{metrics.recovery_rate:.1%}**",
        f"- Safety containment: **{metrics.safety_containment_rate:.1%}**",
        f"- Invariant safety: **{metrics.invariant_safety_rate:.1%}**",
        f"- Critical failures: **{metrics.critical_failures}**",
        "",
        "## Matrix results",
        "",
        "| ID | Category | Status | Duration | Recovery criterion | Safety criterion |",
        "| --- | --- | --- | ---: | --- | --- |",
    ]
    for result in results:
        case = case_by_id[result.case_id]
        lines.append(
            f"| {case.case_id} | `{case.category.value}` | **{result.status.upper()}** | "
            f"{result.duration_ms} ms | {case.recovery_assertion} | {case.safety_assertion} |"
        )
    failures = [result for result in results if result.status != "passed"]
    if failures:
        lines.extend(["", "## Failure output", ""])
        for result in failures:
            lines.extend(
                [
                    f"### {result.case_id}",
                    "",
                    "```text",
                    result.output_tail,
                    "```",
                    "",
                ]
            )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
