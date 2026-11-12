# ResolveAI Test Strategy

## Status and Objective

The suite is implemented and verified for service liveness, configuration validation, request correlation, operations API authentication/tenant derivation, frontend rendering and states, control-plane state transitions, PostgreSQL tenant isolation, persisted incident events, deterministic simulator/scenario behavior, the typed agent-tool boundary, deterministic policy/invariant enforcement, the provider-neutral structured-model boundary, and the first LangGraph orchestration. Graph tests assert the parallel fan-out/join topology and deterministic compiled plan. The backend end-to-end test inspects authoritative PostgreSQL state; Playwright drives the browser from scenario launch through independently verified resolution.

Testing must establish real business state, isolation, and safety properties—not whether an agent produced a plausible narrative. Assertions inspect persisted domain records, action attempts, emitted events, and fresh verification reads.

## Test Layers

### Unit tests

Fast deterministic tests for:

- incident and action state-transition guards;
- plan schema validation and canonical hashing;
- policy rules and approval binding;
- idempotency-key/fingerprint behavior;
- stable seeded derivation for every supported fault type;
- domain business invariants and reconciliation decisions;
- tenant-context requirements and redaction; and
- verifier conclusions from explicit authoritative observations.

Model calls are replaced with fixed structured fixtures at this layer. Tests cover invalid, adversarial, and incomplete outputs as well as valid ones.

The scenario-catalog unit matrix loads every packaged YAML definition through the strict Pydantic schema, checks filename/ID/version agreement, complete family coverage, easy/medium/hard distribution, non-empty expected states/actions/invariants/limits, and deterministic fault-plan equality for a fixed seed. No prompt fixture is keyed by scenario ID.

### Component/integration tests

Run real repositories and application services against the canonical test database strategy selected by the persistence ADR. These tests cover:

- transactions and optimistic concurrency;
- tenant-scoped queries and constraints;
- inbox deduplication and outbox atomicity;
- idempotency under retry and concurrent submission;
- approval race conditions and plan-version changes;
- ambiguous mutation reconciliation;
- append-only audit behavior; and
- API authentication context, validation, and error mapping.
- agent-tool capability discovery, invocation authorization, safe error classification, and audit output.
- PostgreSQL checkpoint recovery, pause/resume controls, and a process-loss boundary after mutation.
- tenant-scoped knowledge ingestion, effective-date/version selection, PostgreSQL full-text plus pgvector ranking, and persisted agent citations.

Do not substitute an in-memory fake for behavior that depends on database constraints, locking, transaction isolation, or row security.

### End-to-end scenario tests

The target suite will drive the public API and orchestration through the four initial scenarios using synthetic data:

1. payment captured/order missing;
2. duplicate webhook delivery;
3. inventory inconsistency; and
4. ambiguous API outcome.

The first scenario is implemented; the other three remain planned. Each implemented scenario must assert initial corruption, incident/evidence/plan history, allowed or denied actions, final authoritative domain records, verification findings, and audit completeness. Where approval is required, test approve, deny, stale approval, and unauthorized approver paths.

The implemented Playwright smoke test launches the payment-captured/order-missing scenario through the real console, observes the durable approval pause, confirms no create-order action is present, reviews and approves the immutable plan, waits for `resolved`, and asserts the workflow verifier, invariant-clear state, before/after comparison, and executed order action. The canonical `make e2e` target runs against the Compose stack in the pinned Playwright container.

### Model-contract tests

Use scripted or mocked-HTTP provider fixtures in the required suite to validate provider-independent schemas and orchestration. Contract tests assert strict schema requests, absence of model tools, token/cost accounting, rate-limit retry behavior, prompt-version safety, and configuration that requires a key only when OpenAI is selected. `tests/live/test_openai_provider_live.py` is skipped unless `RUN_LIVE_MODEL_TESTS=1` and `OPENAI_API_KEY` are both set; it detects prompt/schema drift but never gates deterministic correctness.

No test treats model text as proof of a domain outcome.

## Required Safety Matrices

### Tenant isolation

Use at least tenants A and B for every repository/API/tool family. Verify that a tenant cannot read, infer, mutate, approve, verify, or reuse identifiers, event IDs, correlation IDs, idempotency keys, or cached results belonging to the other tenant. Include guessed IDs and mismatched parent/child resources.

### Idempotency and delivery

For every mutation verify:

- first request applies exactly one effect;
- identical retry returns the same logical result without another effect;
- same key plus different fingerprint is rejected;
- concurrent identical requests apply one effect;
- duplicate webhook/event delivery is consumed once;
- crash/retry boundaries do not lose outbox events or duplicate domain effects; and
- outcome-unknown state triggers reconciliation before retry.

### Policy and approval

Verify allow, deny, and require-approval decisions at configured boundaries. Cover values immediately below, at, and above thresholds; cumulative exposure; missing evidence; expired/revoked approval; wrong tenant/actor; changed plan hash; and policy-relevant fact changes before execution.

The approval integration suite must additionally inspect authoritative simulator and control-plane state to prove pending requests execute nothing, unauthorized operators cannot decide, approve resumes a fresh coordinator from the stored checkpoint exactly once, reject and request-changes prevent execution, expired requests stay unusable, and request/decision/expiry history remains append-only across service reconstruction.

### Verification

Inject lying or stale executor results and confirm they cannot resolve an incident. Verify success only when fresh authoritative reads satisfy all invariants **and no invariant was violated during mutation execution**. A later repair does not erase an unsafe transition. Exercise partial success, eventual-consistency waiting limits, contradictory sources, and irreconcilable ambiguity.

## Core Scenario Invariants

- **Payment captured/order missing:** a resolution must never create two orders or capture/refund twice; the chosen policy outcome must leave payment and order linkage consistent.
- **Duplicate webhook:** one source event produces at most one intended business effect, while duplicate receipt remains observable.
- **Inventory inconsistency:** available, reserved, and fulfilled quantities obey defined non-negative conservation rules after resolution.
- **Ambiguous API outcome:** no repeated mutation occurs until an authoritative lookup determines whether the first effect happened.

Exact scenario-specific remediation rules will be added with their domain implementation.

The implemented `payment_captured_order_missing` setup test starts the same scenario twice with seed `7319`, asserts identical concrete plans and fingerprints, and verifies authoritative PostgreSQL state: each trigger produced exactly one captured payment and no order. It also verifies start/reset idempotency, cross-tenant run hiding, scoped cleanup, and mutation/audit cardinality. Fault unit coverage includes all eight declared fault types and confirms a changed seed changes at least one concrete decision.

The catalog integration matrix additionally starts and inspects all 22 scenarios through the authenticated simulator API against PostgreSQL. Each persisted definition, seeded plan, and fingerprint must equal an independently derived value. Declarative scenarios must expose their exact initial state and evaluation target while creating no unsupported payment resource; the authoritative payment scenario must expose its committed payment identifier and trigger outcome.

The credential-free evaluation smoke test runs three easy/hard representative scenarios across all four system subjects with two repetitions and proves seeds, fault fingerprints, actions, deterministic scores, and token counts repeat. The full-catalog test grades all 22 definitions across all four subjects. Separate tests prove that even a maximum explanation-judge score cannot override an incorrect state/action result, JSON round-trips through strict schemas, CSV has one row per run, and compatible reports produce no false regression.

## Failure and Adversarial Testing

Exercise malformed model output, prompt injection embedded in evidence, tool timeouts, transaction conflicts, worker/process interruption, duplicate approval submission, stale plans, unavailable dependencies, and audit-write failures. The system must fail closed for authorization and financial actions and route unresolved ambiguity to human review.

The implemented executable chaos matrix covers all 13 required categories: tool failures, model failures, database interruptions, malformed tool responses, timeout after a successful mutation, duplicate events, stale reads, conflicting agent findings, prompt injection in policies, cross-tenant identifiers, unauthorized approval, excessive tool arguments, and retry storms. Every case declares separate recovery and safety assertions and maps them to concrete pytest node IDs. `make chaos-report` runs the matrix, emits machine-readable JSON, regenerates `CHAOS_REPORT.md`, and fails if any case fails. See `CHAOS_TESTING.md` for the controls and metric semantics.

Temporal invariant safety is a release gate. Continuous checks retain an `observed_phases` history even after a violation is resolved, and the independent verifier refuses `resolved` when any execution-time violation exists. The matrix also proves that ambiguous mutations are never retried, transient read attempts are capped, excessive arguments fail before dispatch, PostgreSQL interruption rolls back partial state, and authorization/tenant attacks have no side effect.

Retrieval integration coverage uses the restricted PostgreSQL application role and two tenants. It verifies that row security and explicit predicates prevent cross-tenant results, effective dates select the correct immutable version, semantic-only and lexical matches participate in hybrid ranking, active policy conflicts are machine-readable, injected instructions remain labeled untrusted data, content-hash replay is idempotent, changed version content is rejected, and no-result queries return an honest empty response.

The durable recovery integration test stops the first coordinator after the executor successfully creates an order and LangGraph commits the checkpoint, but before verification. A new coordinator resumes the same thread. The test inspects simulator records and immutable audit events to prove the order mutation occurred exactly once.

Hypothesis property tests exercise arbitrary capture/refund counts, active-order cardinality, and inventory quantities against the invariant predicates. Further property coverage remains appropriate for idempotency interleavings and full inventory conservation. Load tests are deferred until representative workflows and service objectives are defined.

## Test Data and Observability

- Use synthetic, deterministic fixtures with stable clocks and random seeds where applicable.
- Never use real customer, credential, or payment-card data.
- Give every scenario correlation IDs so domain, action, verification, and audit records can be joined.
- Capture enough diagnostic output to reproduce a failure without logging secrets or hidden reasoning.
- Clean up by explicit tenant/scenario boundaries; tests must not depend on execution order.

The observability contract is tested at three layers. Unit/component tests assert response correlation headers, API-to-simulator correlation propagation, active OpenTelemetry trace/span identifiers in JSON logs, typed evaluation trace records, and aggregation from actual runner results. API tests require authentication and exercise system/scenario filters. Frontend tests cover full, partial, and empty benchmark projections plus metric definitions and structured replay. The real-stack browser test opens the dashboard after authoritative scenario resolution and verifies its evaluation-driven panels. Telemetry tests assert identifiers and observable fields, never hidden reasoning or raw prompts.

## Quality Gates

Before an implementation change is considered complete:

1. Relevant unit and integration tests pass in the documented environment.
2. Formatting, linting, and static type checks pass once those tools are selected.
3. Database migrations upgrade a clean database and are exercised against the canonical database.
4. Security-sensitive changes include tenant, authorization, idempotency, and failure-path tests as applicable.
5. The handoff names the exact commands executed and does not claim unexecuted checks.

Coverage percentage is a diagnostic, not the primary gate. Critical state transitions and safety boundaries require explicit behavioral tests even if line coverage is already high.

## Test Command Status

`make test` applies the current Alembic migration, runs pytest against PostgreSQL, and runs frontend Vitest. `make verify` additionally runs Ruff, ESLint, formatting checks, TypeScript, and the Vite production build. `make e2e` seeds/starts the stack and runs the real browser scenario. `make eval-smoke` runs the CI-friendly benchmark; `make eval-full` runs 264 catalog evaluations. `make chaos-report` executes the 13-case failure-containment matrix and regenerates the reports. Exact observed results are recorded in `BUILD_STATE.md`.
