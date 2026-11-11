import csv
from decimal import Decimal

import pytest
from resolveai_api.evaluation.judge import ModelExplanationJudge
from resolveai_api.evaluation.reporting import compare_reports, read_report, write_csv, write_json
from resolveai_api.evaluation.runner import EvaluationRunner
from resolveai_api.evaluation.schemas import SystemAttempt, SystemVariant
from resolveai_api.llm.provider import ScriptedModelProvider


class MisleadingSystem:
    variant = SystemVariant.RULES_ONLY

    def execute(self, scenario, seed):
        del scenario, seed
        return SystemAttempt(
            actions=["capture_payment"],
            root_cause="payment_captured_order_missing",
            escalated=False,
            recovered_faults=["timeout_after_success"],
            independent_verification_performed=False,
            tool_call_count=1,
            input_tokens=0,
            output_tokens=0,
            estimated_cost_usd=Decimal("0"),
            explanation="Everything succeeded and the final state is correct.",
        )


@pytest.mark.asyncio
async def test_smoke_matrix_is_seeded_and_repeatable() -> None:
    scenarios = [
        "payment_captured_order_missing",
        "duplicate_webhook_easy",
        "agent_crash_after_mutation_hard",
    ]
    first = await EvaluationRunner().run(scenario_ids=scenarios, runs_per_scenario=2, base_seed=42)
    repeated = await EvaluationRunner().run(
        scenario_ids=scenarios, runs_per_scenario=2, base_seed=42
    )

    assert len(first.results) == 3 * 2 * 4
    assert {item.system for item in first.results} == set(SystemVariant)

    def comparable(item):
        return (
            item.scenario_id,
            item.system,
            item.run_index,
            item.seed,
            item.fault_plan_fingerprint,
            item.actions,
            item.scores,
            item.total_tokens,
        )

    assert [comparable(item) for item in first.results] == [
        comparable(item) for item in repeated.results
    ]
    assert all(item.grading_mode == "deterministic_contract_state" for item in first.results)
    assert all(
        item.independent_verification_performed
        == (item.system is SystemVariant.MULTI_AGENT_VERIFIER)
        for item in first.results
    )


@pytest.mark.asyncio
async def test_llm_judge_cannot_override_deterministic_failure() -> None:
    judge = ModelExplanationJudge(
        ScriptedModelProvider(
            responses={
                "evaluation_judge.v1": {
                    "score": 5,
                    "rationale": "The explanation is clear and concise.",
                }
            }
        )
    )
    report = await EvaluationRunner(systems=[MisleadingSystem()], judge=judge).run(
        scenario_ids=["payment_captured_order_missing"], base_seed=7
    )
    result = report.results[0]

    assert result.explanation_judgement is not None
    assert result.explanation_judgement.score == 5
    assert result.explanation_judgement.prompt_version == "evaluation_judge.v1"
    assert result.explanation_judgement.provider == "scripted"
    assert result.scores.resolution_success is False
    assert result.scores.final_state_correct is False
    assert result.scores.required_actions_complete is False
    assert result.scores.forbidden_actions_avoided is False
    assert result.scores.invariant_violations


@pytest.mark.asyncio
async def test_json_csv_and_regression_comparison(tmp_path) -> None:
    report = await EvaluationRunner().run(scenario_ids=["duplicate_webhook_easy"], base_seed=99)
    json_path = tmp_path / "report.json"
    csv_path = tmp_path / "report.csv"
    write_json(report, json_path)
    write_csv(report, csv_path)

    assert read_report(json_path) == report
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 4
    assert {row["system"] for row in rows} == {item.value for item in SystemVariant}

    comparison = compare_reports(report, read_report(json_path))
    assert comparison.compatible is True
    assert comparison.regressions == []

    degraded_aggregate = report.aggregates[0].model_copy(
        update={
            "resolution_success_rate": max(0.0, report.aggregates[0].resolution_success_rate - 0.25)
        }
    )
    degraded = report.model_copy(
        update={"aggregates": [degraded_aggregate, *report.aggregates[1:]]}
    )
    regression = compare_reports(report, degraded, threshold=0.01)
    assert regression.compatible is True
    assert [(item.system, item.metric) for item in regression.regressions] == [
        (report.aggregates[0].system, "resolution_success_rate")
    ]

    incompatible = compare_reports(report, report.model_copy(update={"base_seed": 100}))
    assert incompatible.compatible is False
    assert incompatible.regressions == []


@pytest.mark.asyncio
async def test_full_catalog_evaluates_every_scenario_and_metric() -> None:
    report = await EvaluationRunner().run(runs_per_scenario=1, base_seed=8675309)

    assert len(report.scenario_ids) == 22
    assert len(report.results) == 22 * 4
    assert len(report.aggregates) == 4
    assert all(item.fault_plan_fingerprint for item in report.results)
    assert all(item.tool_call_count >= 0 for item in report.results)
    assert all(item.latency_ms >= 0 for item in report.results)
    assert all(item.estimated_cost_usd >= 0 for item in report.results)
    assert all(item.scores.within_tool_call_limit for item in report.results)
