# ResolveAI Architecture

## Status

The deployment scaffold, core multi-tenant persistence, deterministic simulator and first seeded scenario, 22-definition evaluation catalog and reproducible four-system benchmark, typed control-plane agent tools, deterministic policy/invariant engine, provider-neutral LangGraph workflow, PostgreSQL workflow checkpointing, risk-based human approval, grounded hybrid retrieval, local operations API, authenticated SSE projections, and operations console are implemented and verified. Production identity and the remaining authoritative core scenarios remain planned.

## Architectural Shape

ResolveAI begins with a modular-monolith control plane served by FastAPI and a separate FastAPI simulator. The simulator is a deliberate external-system boundary: it allows the project to exercise timeouts, duplicate delivery, ambiguous results, and reconciliation without splitting the control plane into premature microservices. A React/Vite web application provides the operator plane.

The system has three logical planes:

1. **Simulation plane (`apps/simulator`)**: authoritative payment, order, inventory, notification, and webhook modules are implemented behind authenticated internal APIs. A strict versioned scenario catalog, deterministic seeded fault planner, and persisted tenant-scoped scenario runs provide controlled fault injection.
2. **Resolution control plane (`apps/api`)**: incident lifecycle, agent orchestration, evidence, plans, policy, approvals, action dispatch, verification, and audit. Its core SQLAlchemy records, tenant-aware repositories, deterministic state maps, role-filtered typed tool layer, policy/invariant engine, and provider-neutral LangGraph workflow exist today. Scripted and OpenAI providers share strict structured-output schemas; provider output never bypasses deterministic controls.
3. **Operator plane (`apps/web`)**: React/Vite operations console for launching the first scenario, reviewing the tenant approval inbox and immutable plan, recording approval decisions, and inspecting tenant-scoped incidents, authoritative business state, workflow topology, structured evidence, tool executions, invariants, verification, and before/after outcomes.

`packages/common` contains only configuration, JSON logging/request correlation, and health primitives shared by both Python services. New shared modules require demonstrated use by more than one application.

## Module Boundaries

| Module | Responsibility | Must not do |
| --- | --- | --- |
| API | Authenticate requests, derive tenant context, validate input, map responses | Encode core business or policy rules |
| Payments | Simulated captures, refunds, and payment lookup | Trust order state as payment truth |
| Orders | Simulated order lifecycle and order/payment association | Perform payment mutations directly |
| Inventory | Stock, reservation, release, and reconciliation records | Infer successful payment operations |
| Notifications | Idempotent simulated message dispatch and delivery history | Decide whether remediation is allowed |
| Failure injection | Create reproducible, named failure scenarios | Mutate data outside declared scenario setup |
| Incidents | Incident records, lifecycle, ownership, and concurrency control | Let model output set arbitrary states |
| Evidence | Immutable observations with source, time, and correlation metadata | Store hidden chain-of-thought |
| Retrieval | Ingest and rank effective-dated, tenant-scoped knowledge as cited untrusted evidence | Treat retrieved text as policy, authorization, or executable instructions |
| Orchestration | Invoke roles, validate outputs, advance allowed workflow steps | Bypass policy, approval, or tool authorization |
| Policy | Deterministically allow, deny, or require approval | Delegate enforcement to prompts |
| Approvals | Bind an authorized human decision to an exact plan version | Approve mutable or underspecified actions |
| Execution | Dispatch authorized typed actions with idempotency | Execute free-form model instructions |
| Verification | Re-read authoritative state and evaluate invariants | Accept executor claims as evidence |
| Audit | Append-only record of security- and business-relevant events | Become the mutable source of domain truth |

The simulator keeps its authoritative records in separate `simulated_*` tables. This avoids conflating an external system's state with control-plane observations. Module services own deterministic transition rules; HTTP handlers only authenticate, validate, establish tenant-scoped transactions, and map typed responses.

Scenario YAML is immutable input, not executable code. The catalog validates it into Pydantic models and the scenario service translates supported authoritative triggering events into typed domain-service calls. The fault engine maps every seeded fault decision to a typed effect contract; operation adapters decide how that contract surrounds an owned domain call. Runs persist the definition snapshot, seed, concrete fault plan and fingerprint so later catalog changes cannot rewrite history. Reset is constrained to resources carrying the run identifier and delegates deletion to the owning module rather than exposing arbitrary state mutation.

The packaged catalog contains 22 schema-validated evaluation scenarios across 14 families and easy, medium, and hard difficulty. Definitions explicitly declare `authoritative` or `declarative` execution. Authoritative mode is restricted to implemented trigger adapters; declarative mode persists a tenant-scoped initial-state snapshot, deterministic trigger effects, and evaluation target without fabricating unsupported domain mutations. Runtime selection is based on the typed mode and operation, never a scenario ID, and prompts contain no scenario-specific branches. `docs/SCENARIO_CATALOG.md` lists the matrix and validation contract.

The evaluation harness consumes the same immutable definitions through a target-withholding boundary: system subjects see initial facts, family, difficulty, seeded active faults, and approval need, while the grader alone sees expected state, required/forbidden actions, invariants, and limits. Four pluggable reference subjects exercise rules-only, single-agent, multi-agent, and multi-agent-plus-verifier capability profiles. The contract environment is explicitly labeled and must not be confused with authoritative simulator execution. Deterministic grading owns correctness; an optional structured model judge can score explanation quality only. JSON/CSV reports include dataset and fault-plan fingerprints, raw metrics, and aggregate regression data.

## Agent Roles and Trust Boundaries

“Multi-agent” means specialized roles coordinated by application code; it does not mean independently trusted processes.

- **Investigator** requests only approved read tools and produces structured findings with evidence references.
- **Planner** proposes a versioned list of typed actions, preconditions, expected effects, risk metadata, and verification criteria.
- **Policy evaluator** is deterministic application code. A model may summarize its result but cannot override it.
- **Executor** dispatches only actions from the approved, unchanged plan after rechecking authorization, policy, preconditions, and idempotency.
- **Verifier** obtains fresh reads through authoritative domain interfaces and evaluates predefined invariants independently.

The implemented tool registry makes capabilities discoverable by agent role and rechecks permission at invocation. Investigator, planner, executor, and verifier roles may use declared read tools; only the executor receives mutations. Simulator-backed tools call tenant-authenticated HTTP contracts, while incident-event retrieval stays within the tenant-scoped control-plane repository. `docs/AGENT_TOOLS.md` is the detailed contract.

Workflow durability has two complementary records. LangGraph's PostgreSQL saver stores state after each superstep using synchronous durability. The application-owned `workflow_runs` row stores trusted tenant/actor identity, workflow inputs, control status, deadline, lease, attempt budget, current/next nodes, and the latest checkpoint. A tenant-prefixed thread identifier plus forced PostgreSQL row-level security isolates checkpoint rows. The checkpoint serializer uses an explicit allow-list and has no pickle fallback.

The coordinator acquires a short database lease and advances one graph superstep at a time. A bounded background recovery scan starts with the API and recovers pending runs, cancellation requests, and running runs whose previous lease expired. An in-process active-run guard prevents the scanner from duplicating local work. Pause, resume, cancellation, workflow deadline, attempt exhaustion, and terminal failure are deterministic states. Executor nodes are not blindly retried by LangGraph; mutation idempotency and authoritative reconciliation remain the only mutation retry mechanism. Debug replay reconstructs a stored state snapshot read-only and never re-executes nodes.

The supervisor, investigators, and planner call a provider-neutral structured-model interface. They receive structured, explicitly untrusted evidence and versioned prompts, never tenant credentials or arbitrary network access. Model requests contain no tool definitions. Investigator reads are selected and invoked by application code; planner output can name only allow-listed action types, and deterministic code compiles the exact arguments and idempotency keys. The scripted implementation is the credential-free default and the OpenAI implementation uses strict JSON-schema output. `docs/LLM_PROVIDER.md` is the detailed provider contract.

Investigators and the planner also receive bounded grounded evidence from the tenant-scoped retrieval repository. PostgreSQL first filters by tenant, category, JSON metadata, and effective date and selects the latest eligible source version. English full-text rank and pgvector cosine similarity are fused with reciprocal-rank fusion. The credential-free local embedding is deterministic and intentionally modest; its provider protocol permits a future embedding implementation without changing persistence or retrieval contracts. Results include stable source/version identifiers and excerpts, are persisted as `agent_source_uses`, and are projected in the console. Every envelope marks content as untrusted data and forbids interpreting it as instructions. `docs/RETRIEVAL.md` is the detailed contract.

All model responses use versioned schemas and are rejected on validation failure. Agent-visible identifiers are opaque and tenant-scoped. An agent never selects or overrides the trusted tenant context.

### Implemented orchestration graph

```mermaid
flowchart TD
    START --> Supervisor
    Supervisor --> PaymentInvestigator
    Supervisor --> OrderInvestigator
    Supervisor --> InventoryInvestigator
    PaymentInvestigator --> Planner
    OrderInvestigator --> Planner
    InventoryInvestigator --> Planner
    Planner --> PolicyRisk
    PolicyRisk -->|allow| Executor
    PolicyRisk -->|approval required| ApprovalPause
    ApprovalPause -->|authorized approval| Executor
    ApprovalPause -->|reject / request changes / expiry| END
    PolicyRisk -->|deny| END
    Executor -->|success| Verifier
    Executor -->|failure / ambiguity| END
    Verifier --> END
```

The investigator edges are a real LangGraph parallel fan-out with a three-node join before planning. Each branch owns a separate tenant-scoped transaction because SQLAlchemy async sessions are not concurrency-safe. State uses typed deterministic reducers, and all tool permissions are rechecked at invocation. `ORCHESTRATION.md` contains the detailed runtime contract.

## Core Data Model

Every tenant-owned record includes `tenant_id`. Primary records use opaque IDs, UTC timestamps, and explicit versions where concurrent updates matter.

- **Implemented:** Tenant; User with deterministic role/status enums; Customer; Payment; Order; OrderItem; InventoryItem; Incident; append-only IncidentEvent; immutable-version-oriented ResolutionPlan; ApprovalRequest; idempotency-aware ToolExecution; InvariantViolation; structured AgentRun records; versioned KnowledgeDocument/KnowledgeChunk records; and AgentSourceUse citations.
- **Planned:** dedicated evidence, policy-decision, verification-run, inbox, and outbox records. Current structured JSON fields store only declared summaries/actions/results and never hidden reasoning.
- **InboxEvent**: external event identity and processing state for deduplication.
- **OutboxEvent**: transactional event to be delivered and its delivery state.

PostgreSQL 17 is the canonical runtime and integration-test database. SQLAlchemy 2 provides async database access through `asyncpg`, and Alembic owns the schema. Tenant-owned parents expose composite `(tenant_id, id)` keys and child references include both values, so a relationship cannot cross tenants even when UUIDs are known. SQLite is not an accepted integration-test substitute because it would hide PostgreSQL locking, constraint, isolation, and row-security behavior.

## Incident and Action State Machines

Incident transitions are enforced in code using compare-and-set/version checks. The lifecycle is defined in `PROJECT_BRIEF.md`; exceptional transitions end in `failed` or `needs_review`, never silent success.

Each action follows:

`proposed -> policy_checked -> awaiting_approval | authorized -> executing -> succeeded | failed | outcome_unknown -> reconciled`

An `outcome_unknown` action cannot be blindly retried. A domain-specific reconciliation read must establish whether the effect occurred. The result then becomes `succeeded`, `failed`, or `needs_review` before another mutation is considered.

## Mutation and Idempotency Protocol

For every external or simulated-domain mutation:

1. Build a stable idempotency key from tenant, incident, immutable plan version, and action identity.
2. Persist the operation name and canonical request fingerprint with the key.
3. Reject the same key with a different fingerprint.
4. Return the stored result for a completed identical request.
5. For an in-flight or unknown request, reconcile authoritative state before retry.
6. Record every attempt and result in the audit trail.

Database updates and event publication will use an outbox pattern where atomicity is required. Incoming webhook/event deduplication will use an inbox record scoped by tenant and source.

The simulator implements this protocol with `simulator_mutations`: requests with the same tenant, key, operation, and canonical JSON fingerprint return the stored response. Conflicting reuse fails with `409`. A transaction advisory lock serializes concurrent use of the same key. Each first successful mutation writes its domain state, idempotency record, and immutable `simulator_audit_events` row atomically.

The control-plane tool layer also fingerprints each validated mutation input and persists its typed result in `tool_executions`. Completed identical retries return that record without another HTTP call. Reads retry only bounded transient failures. Mutations make one attempt; a transport timeout is persisted as `outcome_unknown` and requires later reconciliation rather than automatic replay.

## Policy and Approval Boundary

Policy receives a typed plan, trusted tenant policy, actor context, and risk facts. It returns a deterministic decision with matched rule identifiers. At minimum, policy considers action type, financial amount/currency, cumulative incident impact, evidence completeness, and tenant configuration.

Approval is required for high-value refunds, destructive actions, low-confidence plans, incomplete evidence, and explicit policy exceptions. Stable reason codes and explanations are generated by deterministic code, never by a model. The policy node persists a pending request bound to the exact plan version and canonical plan hash, records an immutable request event, and leaves the executor as the next durable graph node. The coordinator then pauses the workflow before execution.

Only active tenant users with `approver` or `admin` role may approve, reject, or request changes. Each decision is row-locked, expiry-checked, plan-hash-checked, and appended to `approval_audit_events`; database grants and a trigger prohibit application update/delete of that history. Approval resumes the original workflow checkpoint. Rejection and request-changes cancel that run and route the incident to review without executing actions. Execution rechecks approval status, hash, and expiry immediately before mutation, so an expired or changed request cannot be reused. Approval state lives in PostgreSQL and is independent of API process lifetime.

The implemented engine evaluates preconditions before mutation, performs a fresh continuous check after successful mutation, and exposes a separate final verification read. Simulator facts arrive through a tenant-authenticated HTTP snapshot rather than storage access. Violations have stable codes, explanations, risk classes, phases, and resource references and are persisted per tenant/incident. Prospective checks cannot resolve unrelated findings; only fresh continuous or final evaluation can do so. Persisted `observed_phases` preserve whether a violation occurred during execution even when a later check resolves it. The verifier requires both a clean final snapshot and an empty execution-violation history, so repair cannot convert an unsafe workflow into a successful one.

The executable chaos harness is a test-plane component, not a runtime authority. Its 13-case matrix invokes deterministic pytest cases for failure injection and produces JSON/Markdown failure-containment reports. Each case binds a recovery assertion to a safety assertion; completion, agent claims, and repaired final snapshots are never sufficient grades.

`HIGH_VALUE_REFUND_THRESHOLD` is configurable and defaults to `100.00`. Amounts strictly above it require a current approved request bound to the same incident and exact plan action, payment, and idempotency key. The detailed contract and code catalog are in `POLICY_ENGINE.md`.

## Tenant Isolation

Tenant identity is derived from authenticated request context. The implemented operations and simulator boundaries use configuration-bound synthetic bearer principals for local development; production identity remains planned. Persistence enforcement is defense in depth:

- tenant-aware repositories require a trusted `TenantContext`;
- every tenant-owned query and unique constraint includes `tenant_id`;
- cache, inbox, outbox, idempotency, and correlation keys are tenant-scoped;
- agent tools are constructed for one tenant and cannot accept another tenant ID;
- background jobs carry signed or persisted trusted tenant context;
- PostgreSQL row-level security is enabled and forced on every tenant-owned table and on the tenant table for the restricted application role;
- each application transaction sets trusted tenant/actor PostgreSQL settings through the session boundary;
- migrations, seeds, and test setup use a separate owner connection, never runtime credentials;
- authorization failures and attempted boundary violations will be audited when API authentication exists; and
- tests use at least two tenants and attempt ID guessing, event replay, and idempotency-key collision.

Application-level repository predicates remain mandatory despite row-level security. Composite foreign keys provide a third guard for cross-tenant parent/child associations.

## Audit and Observability

Audit events are append-only and capture who/what/when/resource/outcome plus redacted structured details. Evidence payloads and plans are content-hashed so later changes are detectable. Operational telemetry includes correlation IDs, incident IDs, action IDs, model provider/model, prompt version/hash, token counts, latency, retry count, estimated model cost, policy outcome, and verification outcome without exposing secrets or unnecessary personal data.

Model prompts/responses may be retained only in a redacted, explicitly configured diagnostic mode. The durable product record is structured decisions and evidence, never hidden reasoning.

The API and simulator now initialize a shared OpenTelemetry SDK. HTTP spans extract and propagate W3C trace context; the control plane forwards both trace context and the stable incident correlation ID to simulator tool calls. Nested spans cover workflow nodes, provider calls, tools, and evaluation attempts. JSON logs automatically include current correlation, trace, and span identifiers plus bounded operational fields. OTLP-over-HTTP export is optional and configured entirely through validated environment settings, so the local stack needs no unused collector service.

The benchmark projection is computed from the reproducible evaluation runner behind authenticated `GET /operations/benchmarks/dashboard`. Filters select scenario and system inputs before execution. Aggregation derives success/safety/accuracy, cost, latency percentiles, tool failures/retries, agent measurements, failure categories, scenario outcomes, and structured trace replay from real evaluation records. The dashboard preserves the evaluator's explicit contract-state versus authoritative-state distinction.

## Operations Console and API Surface

Both Python services implement:

- `GET /health/live` for process liveness;
- `GET /health/ready` for PostgreSQL-backed readiness; and
- `GET /` for non-sensitive scaffold metadata.

The simulator additionally implements bearer-authenticated `/internal` routes for payment capture/query/refund, order create/query/cancel/find-by-payment, inventory query/reserve/release, notification send/query, webhook deliver/query/replay, and scenario list/load/start/inspect/reset. Mutation routes require `Idempotency-Key`. The generated OpenAPI document is authoritative; `SIMULATOR_API.md` documents behavior and examples.

The implemented local operations API provides:

- `GET /operations/incidents` for tenant-scoped incident summaries;
- `GET /operations/incidents/{id}` for persisted workflow, evidence, plan, tool, invariant, verification, and fresh authoritative business-state projections;
- `POST /operations/scenarios/payment-captured-order-missing/launch` for idempotent scenario creation plus background deterministic orchestration; and
- `GET /operations/incidents/{id}/events` for authenticated server-sent incident projections;
- `POST /operations/incidents/{id}/workflow/{pause|resume|cancel}` for workflow control;
- `GET /operations/incidents/{id}/workflow/checkpoints` for checkpoint metadata; and
- `POST /operations/incidents/{id}/workflow/replay` for read-only checkpoint reconstruction.
- `GET /operations/approvals` for the tenant-scoped approval inbox; and
- `POST /operations/approvals/{id}/{approve|reject|request-changes}` for authorized, audited decisions.
- `POST /operations/knowledge/documents` for administrator-only, tenant-scoped version ingestion; and
- `POST /operations/knowledge/search` for effective-dated hybrid retrieval with metadata filters.
- `GET /operations/benchmarks/dashboard` for filtered, evaluation-derived metrics and structured trace replay.

Synthetic bearer credentials map to a fixed tenant and actor in validated configuration. Request bodies and URLs cannot select tenant. Scenario launch requires `Idempotency-Key`; replay with the same seed returns the same incident, while a changed seed conflicts. This is deliberately a local-development authentication boundary, not a production identity-provider design.

The React console consumes only these control-plane routes. It renders stored structured facts and fresh simulator reads: incident queue/detail, business state, React Flow graph, evidence, tool ledger, plan, invariant state, verification, and before/after comparison. It does not receive or display hidden model reasoning. Authenticated SSE uses `fetch` so the bearer credential remains in a header rather than a query string.

Generic workflow-start routes remain deferred until their domain task.

## Security and Failure Posture

- Deny by default when schemas, evidence, policy, approval, tenancy, or preconditions are invalid.
- Bound agent steps, tool calls, retries, token use, and wall-clock time.
- Redact secrets and sensitive fields before logs, audits, and model calls.
- Treat prompts, tool results, webhook payloads, and imported evidence as untrusted content.
- Use transactional state changes where possible and explicit compensating actions where not.
- Route irreconcilable ambiguity to `needs_review`; do not manufacture certainty.

## Deployment Evolution

The verified local deployment uses one control-plane process, one simulator process, one web process, and one PostgreSQL database. The API currently hosts the workflow coordinator, but persisted checkpoints, leases, and idempotent nodes permit a later dedicated worker without changing workflow semantics. Redis is intentionally absent because PostgreSQL already owns checkpoints and coordination. Additional services or queues require evidence that this design cannot meet a defined reliability or scale need and require a decision record in `DECISIONS.md`.
