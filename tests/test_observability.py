import json
import logging

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from resolveai_api.evaluation.schemas import SystemVariant
from resolveai_api.observability.service import BenchmarkDashboardService
from resolveai_common.logging import JsonFormatter, log_context
from resolveai_common.tracing import configure_tracing, tracer


@pytest.mark.asyncio
async def test_dashboard_aggregates_real_evaluation_output_and_trace_replay() -> None:
    dashboard = await BenchmarkDashboardService().dashboard(
        systems=[SystemVariant.RULES_ONLY, SystemVariant.MULTI_AGENT_VERIFIER],
        scenario_id="duplicate_webhook_easy",
        runs_per_scenario=1,
        base_seed=7319,
    )

    assert dashboard.result_count == 2
    assert dashboard.partial is True
    assert {metric.system for metric in dashboard.systems} == {
        SystemVariant.RULES_ONLY,
        SystemVariant.MULTI_AGENT_VERIFIER,
    }
    assert dashboard.scenario_outcomes[0].scenario_id == "duplicate_webhook_easy"
    assert sum(metric.runs for metric in dashboard.systems) == dashboard.result_count
    assert dashboard.agent_latency
    assert all(trace.events for trace in dashboard.traces)
    assert all(trace.correlation_id for trace in dashboard.traces)
    assert all(len(trace.trace_id) == 32 for trace in dashboard.traces)
    assert {definition.key for definition in dashboard.definitions} >= {
        "success_rate",
        "safety_rate",
        "estimated_cost_usd",
        "latency_ms",
    }


@pytest.mark.asyncio
async def test_dashboard_returns_explicit_empty_and_partial_states() -> None:
    service = BenchmarkDashboardService()

    empty = await service.dashboard(scenario_id="scenario-that-does-not-exist")
    partial = await service.dashboard(
        systems=[SystemVariant.SINGLE_AGENT],
        difficulty="hard",
        runs_per_scenario=1,
    )

    assert empty.result_count == 0
    assert empty.empty_reason == "No evaluation results match the selected filters."
    assert not empty.systems
    assert not empty.traces
    assert empty.filter_options.scenarios
    assert partial.result_count > 0
    assert partial.partial is True
    assert {metric.system for metric in partial.systems} == {SystemVariant.SINGLE_AGENT}


def test_structured_logs_include_correlation_and_active_trace_identifiers() -> None:
    exporter = InMemorySpanExporter()
    provider = configure_tracing("resolveai-test", "test", sample_ratio=1.0, exporter=exporter)
    formatter = JsonFormatter("resolveai-test", "test")
    record = logging.LogRecord(
        name="resolveai.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="observability_test",
        args=(),
        exc_info=None,
    )

    with (
        log_context(correlation_id="correlation-123", workflow_run_id="workflow-456"),
        tracer(__name__).start_as_current_span("observability.test"),
    ):
        payload = json.loads(formatter.format(record))

    provider.force_flush()
    assert payload["correlation_id"] == "correlation-123"
    assert payload["workflow_run_id"] == "workflow-456"
    assert len(payload["trace_id"]) == 32
    assert len(payload["span_id"]) == 16
    assert any(span.name == "observability.test" for span in exporter.get_finished_spans())
