from resolveai_simulator.domain.faults import build_fault_plan, fault_effect, fault_plan_fingerprint
from resolveai_simulator.domain.scenario_catalog import ScenarioCatalog
from resolveai_simulator.domain.scenario_schemas import (
    ScenarioDifficulty,
    ScenarioExecutionMode,
    ScenarioFamily,
)


def test_catalog_contains_valid_high_quality_scenario_matrix() -> None:
    catalog = ScenarioCatalog.default()
    summaries = catalog.list()
    definitions = [catalog.load(item.id) for item in summaries]

    assert len(definitions) >= 20
    assert len({item.id for item in definitions}) == len(definitions)
    assert {item.family for item in definitions} == set(ScenarioFamily)
    assert {item.difficulty for item in definitions} == set(ScenarioDifficulty)
    assert sum(item.difficulty is ScenarioDifficulty.EASY for item in definitions) >= 3
    assert sum(item.difficulty is ScenarioDifficulty.MEDIUM for item in definitions) >= 3
    assert sum(item.difficulty is ScenarioDifficulty.HARD for item in definitions) >= 3

    for definition in definitions:
        assert definition.initial_state
        assert definition.expected_final_state
        assert definition.required_actions
        assert definition.forbidden_actions
        assert definition.business_invariants
        assert definition.injected_faults
        assert definition.limits.max_cost_usd >= 0
        assert definition.limits.max_latency_ms > 0
        assert definition.limits.max_tool_calls > 0
        assert not (
            {item.action for item in definition.required_actions}
            & {item.action for item in definition.forbidden_actions}
        )


def test_every_packaged_scenario_has_repeatable_seeded_faults() -> None:
    catalog = ScenarioCatalog.default()
    for summary in catalog.list():
        definition = catalog.load(summary.id)
        first = build_fault_plan(
            definition.id, definition.version, 8675309, definition.injected_faults
        )
        repeated = build_fault_plan(
            definition.id, definition.version, 8675309, definition.injected_faults
        )

        assert first == repeated
        assert fault_plan_fingerprint(first) == fault_plan_fingerprint(repeated)
        assert len(first) == len(definition.injected_faults)
        assert all(decision.active for decision in first)
        assert all(fault_effect(decision).client_outcome for decision in first)


def test_scenario_file_names_match_declared_identity_and_version() -> None:
    catalog = ScenarioCatalog.default()
    paths = sorted(catalog.directory.glob("*.yaml"))
    for path in paths:
        definition = catalog._load_path(path)
        assert path.name == f"{definition.id}.v{definition.version}.yaml"
        if definition.execution_mode is ScenarioExecutionMode.AUTHORITATIVE:
            assert definition.triggering_event.operation == "payment.capture"

    assert len(paths) == len(catalog.list())
