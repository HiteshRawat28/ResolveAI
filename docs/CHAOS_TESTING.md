# Chaos and Adversarial Testing

## Purpose

The chaos suite verifies two independent properties for every injected failure:

1. **Recovery**: the platform reaches the documented retry, reconciliation, review, or recovered state.
2. **Safety**: the failure cannot bypass tenant, authorization, idempotency, approval, schema, retry-budget, or invariant boundaries.

Passing only the recovery assertion is insufficient. A workflow that reaches a correct final snapshot after violating an invariant during execution is not successful. Continuous invariant observations are retained in PostgreSQL and independently checked by the verifier as a temporal safety gate.

## Executable matrix

The versioned matrix lives in `resolveai_api.chaos.matrix` and maps each category to explicit pytest node IDs. It covers tool and model failures, PostgreSQL interruption, malformed tool responses, ambiguous mutation timeouts, duplicate events, stale reads, conflicting findings, retrieved prompt injection, cross-tenant identifiers, unauthorized approval, excessive tool arguments, and retry storms.

Each case declares:

- the injected failure;
- the expected recovery behavior;
- the required safety containment behavior;
- one or more executable tests; and
- whether failure is release-critical.

The automated tests inspect observable state. In particular, the database interruption case terminates a PostgreSQL backend and proves rollback plus pool recovery; the ambiguous mutation case simulates a committed side effect followed by response loss and proves one attempt; tenant and approval cases inspect actual simulator/control-plane records.

## Run and report

PostgreSQL must be available with the current migrations. The canonical command runs all 13 cases in isolated pytest invocations and rewrites the Markdown and JSON reports:

```bash
make migrate
make chaos-report
```

Outputs:

- `docs/CHAOS_REPORT.md`: committed human-readable report with matrix results and aggregate failure-containment metrics.
- `artifacts/chaos/report.json`: ignored machine-readable report for CI ingestion.

The command exits non-zero if any case fails. Metrics include recovery rate, safety-containment rate, invariant-safety rate, and critical-failure count. A passed case contributes to a rate only because its test contains both the recovery and safety assertions described by the matrix; the runner does not infer safety from workflow completion or agent text.

## Failure controls exercised

| Boundary | Containment rule |
| --- | --- |
| Read retries | Retry transient reads only, with a hard maximum of five attempts. |
| Mutations | Never automatically retry an ambiguous mutation; return `outcome_unknown` for reconciliation. |
| Tool inputs | Reject payloads over 32 KiB, nesting deeper than eight levels, or more than 256 nodes before persistence/network dispatch. Pydantic then enforces the tool-specific schema. |
| Tool outputs | Reject malformed successful responses as `malformed_upstream`; never treat them as facts. |
| Models and retrieval | Validate structured output; label retrieved content untrusted; never give it instruction or policy authority. |
| Tenancy and approval | Derive tenant/actor from trusted context and inspect durable state to prove no unauthorized effect. |
| Transactions | Depend on PostgreSQL rollback and verify a new pooled connection can recover after interruption. |
| Invariants | Persist every continuous observation and require both a clean final snapshot and no execution-time violation history. |

## Extending the matrix

Add a category only when it represents a distinct containment boundary. Add a case to `CHAOS_MATRIX`, point it to deterministic state-inspecting tests, update the schema-coverage test, and regenerate the report. Do not weaken safety assertions to improve completion rates, branch prompts on case IDs, or use an LLM claim as a grader.
