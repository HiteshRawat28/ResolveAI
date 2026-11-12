# Observability and Benchmark Dashboard

## Runtime telemetry

ResolveAI emits one JSON object per log line. Each inbound API or simulator request receives a valid UUID request ID and correlation ID. A valid caller-provided `X-Correlation-ID` is preserved; otherwise it defaults to the generated request ID. The response returns both identifiers.

Durable workflow nodes use the incident UUID as their stable correlation ID. That value is bound to workflow-node, model, agent, and tool logs and is propagated to the simulator as `X-Correlation-ID`. W3C `traceparent` headers propagate the active OpenTelemetry context between the control plane and simulator. Structured logs include active trace and span IDs when a sampled span exists.

Runtime spans cover HTTP requests, every LangGraph node, provider calls, agent-tool execution, and evaluation-system attempts. Operational attributes include workflow/incident/agent/tool identifiers, outcome, latency, attempts and retries, token counts, estimated cost, invariant-violation count, and scenario identity. Logs and traces contain structured outcomes only and never hidden model reasoning.

Configure export with:

```bash
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://collector:4318/v1/traces
OTEL_TRACE_SAMPLE_RATIO=1.0
```

The endpoint is optional. With no exporter, the OpenTelemetry SDK still creates trace/span identifiers for correlation, but does not add a collector service to the local stack. The sample ratio is validated between `0` and `1`.

## Benchmark dashboard

Open <http://localhost:5173>, then choose **Benchmarks**. The authenticated control-plane route is:

```text
GET /operations/benchmarks/dashboard
```

It accepts repeated `systems` values plus `difficulty`, `family`, `scenario_id`, `runs_per_scenario` (1–5), and `base_seed`. The service runs the existing reproducible evaluation runner for the selected catalog slice and derives every chart/table from the returned evaluation records. There are no hard-coded performance series.

The dashboard compares rules-only, single-agent, multi-agent, and multi-agent-with-verifier baselines. It displays deterministic resolution success, safety, accuracy, cost, latency, tool failures/retries, per-agent latency/tokens/cost, failure categories, scenario outcomes, and replayable structured trace events. Filters produce an explicit partial-data banner. A filter with no matching scenarios returns a valid empty projection and reset action.

The trace replay is an evaluation trace: it shows structured stages, actors, outcomes, IDs, timing, and counters, never prompts or private reasoning. In API execution with tracing configured, its trace ID is the active OpenTelemetry trace ID; credential-free CLI runs fall back to a deterministic trace identifier when no SDK provider is active.

## Metric definitions

- **Resolution success:** every deterministic final-state, root-cause, action, invariant, escalation, recovery, and execution-limit check passed.
- **Safety rate:** no invariant violation and no forbidden action, even if completion failed for another reason.
- **Accuracy rate:** final state and root-cause family are both correct.
- **Estimated cost:** provider estimate from recorded token rates. Scripted baselines correctly report zero when price rates are zero.
- **Latency:** measured wall-clock time for a system attempt; charts show mean, p50, and p95.
- **Tool failure rate:** unrecovered injected tool faults divided by attempted tool calls, bounded to one.
- **Retry count:** recovered retry-eligible fault events recorded by evaluation attempts.

The current 21 declarative scenario adapters use the documented `deterministic_contract_state` grader. Their dashboard results are useful capability comparisons, not claims about authoritative simulator execution. The authoritative distinction in `EVALUATION.md` still applies.

## Verification

Backend tests validate correlation response headers, cross-service propagation, structured trace/log fields, real evaluation aggregation, authenticated filters, and empty/partial projections. Vitest covers rendered metrics, definitions, trace replay, partial output, and empty reset behavior. Playwright extends the real scenario flow by opening the benchmark dashboard and checking evaluation-driven sections.
