# Provider-Neutral LangGraph Orchestration

## Status

The first orchestration for `payment_captured_order_missing` is **Implemented** and **Verified**. It uses LangGraph `1.2.20`, a provider-neutral structured-model interface, a credential-free scripted default, and an opt-in OpenAI implementation.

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
    J --> PL[Planner: structured model]
    PL --> R[Policy / risk check]
    R -->|allow| E[Executor]
    R -->|approval required| A[Durable approval pause]
    A -->|approved| E
    A -->|rejected / changes / expired| X[Stop safely]
    R -->|deny| X
    E -->|successful actions| V[Verifier]
    E -->|failure or ambiguity| X
    V -->|fresh state satisfies criteria| D[Resolved]
    V -->|verification fails| N[Needs review]
```

The three investigator nodes use separate tenant-scoped database transactions and therefore execute safely in parallel without sharing an `AsyncSession`. All investigator tools are read-only. LangGraph waits for all three branches before invoking the planner.

## Model Contract and Deterministic Compiler

The supervisor, payment/order/inventory investigators, and planner use versioned prompts and strict Pydantic outputs through the same provider protocol. Normal development and tests use `ScriptedModelProvider`; `OpenAIModelProvider` uses the Responses API. Every call records prompt version/hash, model, attempts, token counts, latency, and estimated cost on its tenant-scoped `AgentRun`.

Investigators receive no mutation tools. In fact, model requests receive no tool definitions at all: application code invokes each fixed read tool and supplies only the resulting structured evidence. The planner may recommend only two allow-listed action names for the first scenario. Deterministic code requires authoritative evidence that the payment is captured and no order is linked, rejects unknown evidence references or action sequences, and compiles exact typed arguments and stable idempotency keys:

1. create the missing order with a stable incident-derived idempotency key;
2. send the recovery notification with a separate stable key.

The planner persists an immutable-oriented versioned `ResolutionPlan` and its canonical hash. The policy node independently evaluates every compiled action and advances only an allowed plan. Provider failure, refusal, malformed output, or schema failure is recorded with a safe error code and fails the workflow closed.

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
- A policy denial stops before execution. An approval requirement persists an exact-plan request and pauses the durable run with executor still next; no mutation occurs until an authorized approval resumes that checkpoint.
- A failed, ambiguous, or invariant-producing mutation routes to `needs_review`.
- A failed final verification routes to `needs_review`; only successful verification marks the plan complete and incident resolved.

LangGraph state is persisted with `AsyncPostgresSaver` and synchronous durability after each superstep. Every workflow also has a tenant-scoped `WorkflowRun` control row and tenant-prefixed thread ID. Forced RLS protects both stores. Checkpoint deserialization permits only explicitly listed ResolveAI state types and does not enable pickle fallback.

The coordinator advances one superstep per boundary and renews a short lease. A recovery scanner handles pending and cancellation-requested runs immediately and expired-lease runs after process loss; an active-run guard prevents duplicate execution inside one process. Read/model nodes have bounded transient retry policies. The executor has a one-attempt graph policy because external mutation retries remain owned by durable idempotency and authoritative reconciliation.

Each run has a wall-clock deadline and attempt budget. Operators can pause, resume, or request cancellation. Cancellation and timeout finish in `needs_review`; exhausted attempts or an unhandled failure enter `dead_letter`. Checkpoint replay is read-only debugging: it reconstructs state but cannot execute a node or mutation.

The restart integration test terminates the first coordinator immediately after the executor checkpoint, creates a new coordinator, and resumes at verification. It asserts authoritative simulator tables contain exactly one order and one `order.create` audit event.

## Human Approval Boundary

Deterministic risk evaluation requires approval for destructive actions, high-value refunds, low-confidence plans, incomplete evidence, and policy exceptions. The request stores stable reasons, expiry, plan version, and canonical plan hash. Decisions require an active tenant user with `approver` or `admin` role and append an immutable audit event containing actor, transition, comment, and safe metadata.

Approval extends the resumed run deadline and continues from the stored policy checkpoint. Rejection and request-changes terminate the current run in review; request-changes deliberately does not let operators edit or replace a plan in place. The executor performs a fresh approval/hash/expiry check immediately before dispatch. A new API process reads the same request, audit history, workflow control row, and LangGraph checkpoint from PostgreSQL, so restart does not erase or bypass the boundary.
