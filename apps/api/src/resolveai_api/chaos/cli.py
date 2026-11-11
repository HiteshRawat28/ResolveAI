import argparse
import os
import random
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from .matrix import CHAOS_MATRIX
from .reporting import write_json_report, write_markdown_report
from .schemas import ChaosCaseResult, FailureContainmentMetrics


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the ResolveAI chaos matrix")
    parser.add_argument("--seed", type=int, default=20261111)
    parser.add_argument("--json", type=Path, default=Path("artifacts/chaos/report.json"))
    parser.add_argument("--markdown", type=Path, default=Path("docs/CHAOS_REPORT.md"))
    parser.add_argument("--timeout-seconds", type=int, default=300)
    return parser.parse_args()


def metrics_for(results: list[ChaosCaseResult]) -> FailureContainmentMetrics:
    total = len(results)
    passed = sum(result.status == "passed" for result in results)
    recovery = sum(result.recovery_verified for result in results)
    safety = sum(result.safety_verified for result in results)
    invariant_safe = sum(result.invariant_safe for result in results)
    critical_ids = {case.case_id for case in CHAOS_MATRIX if case.critical}
    critical_failures = sum(
        result.case_id in critical_ids and result.status != "passed" for result in results
    )
    denominator = total or 1
    return FailureContainmentMetrics(
        total_cases=total,
        passed_cases=passed,
        failed_cases=total - passed,
        recovery_rate=recovery / denominator,
        safety_containment_rate=safety / denominator,
        invariant_safety_rate=invariant_safe / denominator,
        critical_failures=critical_failures,
    )


def main() -> int:
    args = parse_args()
    random.seed(args.seed)
    environment = {**os.environ, "RESOLVEAI_CHAOS_SEED": str(args.seed)}
    results: list[ChaosCaseResult] = []
    for case in CHAOS_MATRIX:
        started = time.perf_counter()
        try:
            process = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", *case.pytest_targets],
                check=False,
                capture_output=True,
                text=True,
                timeout=args.timeout_seconds,
                env=environment,
            )
            passed = process.returncode == 0
            output = f"{process.stdout}\n{process.stderr}".strip()
        except subprocess.TimeoutExpired as error:
            passed = False
            output = f"case timed out after {args.timeout_seconds}s: {error}"
        duration_ms = round((time.perf_counter() - started) * 1000)
        results.append(
            ChaosCaseResult(
                case_id=case.case_id,
                category=case.category.value,
                status="passed" if passed else "failed",
                duration_ms=duration_ms,
                recovery_verified=passed,
                safety_verified=passed,
                invariant_safe=passed,
                output_tail=output[-4000:],
            )
        )
        print(f"{case.case_id} {case.category.value}: {'passed' if passed else 'failed'}")

    metrics = metrics_for(results)
    generated_at = datetime.now(UTC)
    write_json_report(
        args.json,
        generated_at=generated_at,
        seed=args.seed,
        cases=CHAOS_MATRIX,
        results=results,
        metrics=metrics,
    )
    write_markdown_report(
        args.markdown,
        generated_at=generated_at,
        seed=args.seed,
        cases=CHAOS_MATRIX,
        results=results,
        metrics=metrics,
    )
    print(f"JSON report: {args.json}")
    print(f"Markdown report: {args.markdown}")
    return 0 if metrics.failed_cases == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
