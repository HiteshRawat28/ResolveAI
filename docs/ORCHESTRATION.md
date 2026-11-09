# Deterministic LangGraph Orchestration

## Status

The first scripted orchestration for `payment_captured_order_missing` is **Implemented** and **Verified**. It uses LangGraph `1.2.20` and no real model provider.

## Typed State

`WorkflowState` contains the incident, investigation tasks, evidence, findings, candidate root causes, resolution plan, risk decisions, tool executions, verification results, final status, and completed node names. Nested values are strict Pydantic models. Stored summaries contain structured facts and decisions only; they never contain private reasoning.

Parallel list updates use deterministic reducers. Investigation tasks merge by node so an assigned task becomes completed rather than producing duplicate task records.

## Workflow

```mermaid
flowchart LR
    S[Supervisor] --> P[Payment investigator]
    S --> O[Order investigator]
    S --> I[Inventory investigator]
    P --> J[Parallel join]
    O --> J
    I --> J
    J --> PL[Planner: scripted model]
    PL --> R[Policy / risk check]
    R -->|allow| E[Executor]
    R -->|deny or approval| X[Stop safely]
    E -->|successful actions| V[Verifier]
    E -->|failure or ambiguity| X
    V -->|fresh state satisfies criteria| D[Resolved]
    V -->|verification fails| N[Needs review]
```

The three investigator nodes use separate tenant-scoped database transactions and therefore execute safely in parallel without sharing an `AsyncSession`. All investigator tools are read-only. LangGraph waits for all three branches before invoking the planner.

## Scripted Model Contract

`ScriptedResolutionModel` is a deterministic structured-output fixture. For the first scenario it requires authoritative evidence that the payment is captured and no order is linked, then proposes exactly two schema-validated actions:

1. create the missing order with a stable incident-derived idempotency key;
2. send the recovery notification with a separate stable key.

The planner persists an immutable-oriented versioned `ResolutionPlan` and its canonical hash. The policy node independently evaluates every action and advances only an allowed plan.

## Independent Verification

The verifier does not consume executor success as proof. It performs fresh read-tool calls for payment, orders, and notification, followed by the policy engine's fresh authoritative invariant snapshot. Resolution requires all of the following:

- payment remains captured;
- exactly one active order references the payment;
- the notification is authoritatively queryable as sent; and
- final invariant evaluation returns `allow`.

The scenario uses exactly eight agent tool calls, matching its declared limit: three investigation reads, two execution mutations, and three verification reads. Policy snapshot reads are deterministic control-plane checks, not agent tool calls.

## Persistence and Failure Behavior

- Investigator, planner, executor, and verifier activity is recorded in `AgentRun` rows.
- Every tool invocation remains a tenant-scoped `ToolExecution`.
- Incident status transitions and structured policy/verification results are append-only incident events.
- A policy denial or approval requirement stops before execution.
- A failed, ambiguous, or invariant-producing mutation routes to `needs_review`.
- A failed final verification routes to `needs_review`; only successful verification marks the plan complete and incident resolved.
