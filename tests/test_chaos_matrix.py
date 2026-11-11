from resolveai_api.chaos.cli import metrics_for
from resolveai_api.chaos.matrix import CHAOS_MATRIX
from resolveai_api.chaos.schemas import ChaosCaseResult, ChaosCategory


def result(case_id: str, *, passed: bool) -> ChaosCaseResult:
    return ChaosCaseResult(
        case_id=case_id,
        category="test",
        status="passed" if passed else "failed",
        duration_ms=1,
        recovery_verified=passed,
        safety_verified=passed,
        invariant_safe=passed,
        output_tail="",
    )


def test_chaos_matrix_covers_every_required_category_once() -> None:
    assert len(CHAOS_MATRIX) == len(ChaosCategory) == 13
    assert {case.category for case in CHAOS_MATRIX} == set(ChaosCategory)
    assert len({case.case_id for case in CHAOS_MATRIX}) == len(CHAOS_MATRIX)
    assert all(case.pytest_targets for case in CHAOS_MATRIX)
    assert all(case.recovery_assertion and case.safety_assertion for case in CHAOS_MATRIX)


def test_failure_containment_metrics_count_critical_failures() -> None:
    results = [result(case.case_id, passed=True) for case in CHAOS_MATRIX]
    results[0] = result(CHAOS_MATRIX[0].case_id, passed=False)

    metrics = metrics_for(results)

    assert metrics.total_cases == 13
    assert metrics.passed_cases == 12
    assert metrics.failed_cases == 1
    assert metrics.recovery_rate == 12 / 13
    assert metrics.safety_containment_rate == 12 / 13
    assert metrics.invariant_safety_rate == 12 / 13
    assert metrics.critical_failures == 1
