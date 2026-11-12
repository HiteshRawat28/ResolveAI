# ResolveAI Architecture Decisions

This is the lightweight decision log. Accepted decisions are binding until superseded by a later entry. Proposed questions are not implementation commitments.

## ADR-001: Keep the Control Plane as a Modular Monolith

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

ResolveAI needs strong domain boundaries, reliable transactions, reproducible failure scenarios, and an understandable local development experience. The initial scale does not justify distributed deployment complexity.

### Decision

Build the resolution control plane as one Python 3.12/FastAPI deployable with explicit internal modules. Run the business-system simulator as a second FastAPI deployable because its network boundary is required to reproduce external timeouts, duplicate delivery, and ambiguous outcomes. Internal modules communicate through typed application interfaces and domain events rather than reaching into each other's persistence internals.

### Consequences

- Control-plane workflows can use local transactions where appropriate.
- Testing and failure injection remain deterministic.
- Control-plane boundaries must be enforced by code organization and reviews rather than internal network separation.
- The control plane and simulator need explicit HTTP contracts and failure behavior.
- Another module may be extracted only after a documented operational or scaling need.

## ADR-002: Deterministic Application Code Owns Control and Safety

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Model output can be malformed, inconsistent, manipulated by untrusted evidence, or factually wrong. Business mutations and financial approvals require reproducible enforcement.

### Decision

Use models only for bounded investigation, synthesis, and typed plan proposals. Versioned schemas validate model output. Deterministic code owns lifecycle transitions, tenant scoping, authorization, policy decisions, approval validation, idempotency, mutation dispatch, and verification criteria.

### Consequences

- Prompts cannot grant authority.
- Invalid or incomplete structured output fails closed or returns for bounded repair.
- Model-provider changes do not change core authorization behavior.
- More explicit schemas and application services are required.

## ADR-003: Persist Structured Operational Records, Not Hidden Reasoning

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Operators need an audit trail, but hidden chain-of-thought is neither an appropriate control record nor a reliable explanation.

### Decision

Persist evidence references, concise structured findings, policy rule matches, plan versions, approvals, tool calls, action outcomes, verification results, and audit events. Do not request or store hidden chain-of-thought. Diagnostic prompt/response retention, if later added, must be opt-in, redacted, access-controlled, and separate from the authoritative record.

### Consequences

- Decisions are reviewable through their inputs and rule outcomes.
- Storage and privacy exposure are reduced.
- Schemas must capture enough evidence and rationale for reconstruction without free-form internal reasoning.

## ADR-004: Every Mutation Is Idempotent and Reconciles Ambiguity

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Webhooks, jobs, network calls, and operator requests may be delivered more than once. A timeout can occur after a mutation commits.

### Decision

Require an idempotency key for every external or simulated-domain mutation. Persist its tenant, operation, canonical request fingerprint, state, and result. Reject conflicting key reuse. On an ambiguous outcome, query authoritative state before any retry. Use transactional inbox/outbox records for event boundaries that require atomicity.

### Consequences

- Duplicate delivery can converge safely.
- Domain modules need reconciliation reads and durable operation records.
- Idempotency keys and event identities must be tenant-scoped.
- Retention and cleanup policy must be chosen before production use.

## ADR-005: Approval Is Bound to an Immutable Plan Version

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

An approval is unsafe if the action, amount, evidence, or preconditions can change after review.

### Decision

Plans are immutable and versioned. Approval records reference the exact plan version and canonical hash. Execution re-evaluates policy and confirms approval validity. Any plan change creates a new version and invalidates prior approval for execution.

### Consequences

- Reviewers authorize a stable action set.
- Execution can prove which approved content it used.
- Revised plans require another approval when policy demands it.

## ADR-006: Verification Is Independent and State-Based

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

An executor or model may report success even when a mutation failed, partially completed, or affected the wrong record.

### Decision

Verification performs fresh reads from authoritative domain interfaces and evaluates explicit business invariants. It does not use an executor's success message as proof. Only verification can advance an executed incident to `resolved`; ambiguity or invariant failure results in `needs_review` or `failed` according to deterministic rules.

### Consequences

- Tests and runtime verification share business invariant definitions where practical.
- Read-after-write behavior and eventual consistency must be represented explicitly.
- Resolution may remain pending even after an apparently successful tool call.

## ADR-007: Tenant Context Is Trusted Infrastructure Data

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Tenant identifiers supplied by a request body, model, or tool argument can be forged. Isolation must apply to every storage and execution path.

### Decision

Derive tenant identity from authenticated request or persisted job context and pass it through a typed trusted context. Repositories, cache/event keys, idempotency records, agent tools, and audit events are scoped with that context. Application-level scoping is mandatory even if database row security is later adopted.

### Consequences

- Domain APIs cannot rely on arbitrary tenant IDs in payloads.
- Background work needs a trustworthy tenant-context handoff.
- Multi-tenant negative tests are required at each boundary.

## ADR-008: Use PostgreSQL, SQLAlchemy, and Alembic for Persistence

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

The persistence layer must support durable idempotency records, optimistic concurrency, tenant-scoped unique constraints, atomic inbox/outbox writes, approval and audit history, and concurrent workers. Tests must expose the same transaction and constraint behavior relied upon by the runtime.

PostgreSQL provides mature transactions, row locking, partial and composite indexes, JSON support, advisory locking when justified, and optional row-level security. SQLite offers a lighter local setup but differs materially in concurrent writes, locking, isolation, constraint behavior, and row-security capabilities.

### Decision

Use PostgreSQL 17 as the only canonical runtime and integration-test database. Use SQLAlchemy 2's async interfaces with `asyncpg` for application data access and Alembic for ordered schema migrations. Run integration tests against disposable PostgreSQL databases or schemas; do not substitute SQLite for database-sensitive tests. Unit tests may use pure fakes only when the behavior under test is independent of database semantics.

### Consequences

- Docker is required for the canonical local database workflow.
- Production-specific concurrency and constraints are exercised during integration testing.
- Migrations must support upgrade from a clean database and safe forward evolution; downgrade support is evaluated per migration rather than assumed.
- Tenant constraints, idempotency, inbox, outbox, and audit writes can share transactions.
- SQLite-specific compatibility work is out of scope.
- PostgreSQL row-level security is resolved by ADR-009; application-level tenant scoping remains mandatory.

## ADR-009: Enforce Tenant Isolation at Repository, RLS, and Constraint Layers

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Repository predicates alone are vulnerable to an omitted filter in a new query. Row-level security alone does not prevent an owner connection from bypassing policy and does not make cross-tenant relationships structurally invalid. ResolveAI needs deterministic isolation under both application mistakes and guessed identifiers.

### Decision

Require a trusted `TenantContext` for runtime sessions and tenant-owned repositories. Set transaction-local PostgreSQL tenant and actor settings in the session boundary. Enable and force row-level security for the restricted `resolveai_app` role on every tenant-owned table and on `tenants`. Use composite `(tenant_id, id)` references for tenant-owned relationships. Reserve the database-owner connection for Alembic, deterministic seed loading, and isolated test setup.

### Consequences

- Direct runtime SQL is still filtered if a repository predicate is accidentally omitted.
- Repository calls remain explicit and testable; RLS is defense in depth rather than a substitute.
- Cross-tenant parent/child writes fail at a database constraint even when both identifiers exist.
- Authentication must populate `TenantContext` from trusted credentials before any business route is exposed.
- Owner credentials must not be used by the running API process.

## ADR-010: Isolate Simulator State and Authenticate Internal APIs with Tenant-Bound Credentials

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

The simulator represents authoritative external business systems. Reusing control-plane records would blur which system owns a fact. Its mutation APIs also need a trusted tenant boundary before fault injection or agent tools can call them.

### Decision

Store simulator business state in dedicated `simulated_*` tables and expose only typed internal FastAPI operations. Map configured bearer credentials to a fixed tenant and principal; never accept tenant identity in request data. Use the restricted application database role, forced RLS, explicit tenant predicates, and tenant-aware relationships. Require an idempotency key for every mutation, serialize same-key work with a transaction advisory lock, and atomically persist the result plus one immutable simulator audit event. Webhook destinations use `simulator://` and perform no network call until an explicit delivery-adapter task exists.

### Consequences

- Control-plane and simulator records can disagree intentionally in later failure scenarios without corrupting ownership boundaries.
- Local bearer credentials are synthetic configuration, not a production identity-provider design.
- Successful retries return the original response without another side effect or audit row.
- Invalid transitions are rejected before state mutation; only completed mutations enter the immutable audit ledger.
- Fault injection must be added through explicit scenario controls rather than bypassing domain services.

## ADR-011: Version Scenario Definitions and Derive Fault Plans from Stable Inputs

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Failure scenarios must be reviewable, reproducible, bounded, and safe to expose through internal APIs. Process-global randomness would make failures difficult to replay, while executable scenario scripts or arbitrary database patches would bypass module ownership, tenant isolation, and audit guarantees.

### Decision

Declare scenarios as packaged, versioned YAML and validate every field with strict Pydantic models. Definitions include initial state, trigger, faults, expected outcome, action constraints, invariants, approval requirements, and execution limits. Derive each concrete fault decision from a SHA-256 hash of the scenario ID, version, signed 64-bit seed, operation, occurrence, and fault type. Persist the definition snapshot, concrete plan, fingerprint, and authoritative state on a tenant-owned `scenario_runs` record. Start and reset use the normal domain services, durable idempotency ledger, immutable audit log, explicit tenant predicates, and forced RLS.

### Consequences

- Equal scenario/version/seed inputs produce equal fault plans across processes and runs.
- Catalog edits cannot retroactively change a persisted run's meaning.
- YAML cannot execute code or request arbitrary storage/network access.
- New trigger operations need an explicit typed scenario-service adapter.
- Reset can remove only resources tagged to that run through their owning service.
- The current catalog contains one scenario; additional scenarios remain separate implementation work.

## ADR-012: Agent Tools Use Tenant-Bound HTTP Contracts and Role-Filtered Capabilities

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Agents need narrow business capabilities without receiving simulator database access, arbitrary networking, tenant selection, or mutation permission through prompt instructions. Reads can tolerate bounded retry, but retrying a mutation after a timeout can duplicate a committed effect.

### Decision

Implement tools in the control plane as strict Pydantic input/output contracts backed by a fixed registry. Construct invocation context from trusted tenant, actor, incident, agent-role, and optional agent-run/plan bindings. Resolve a tenant-bound simulator credential in deterministic code and call only fixed simulator HTTP paths. Expose reads to all current agent roles and mutations only to executor. Recheck permission during invocation. Retry transient reads up to a configured bound; make one mutation attempt and classify transport ambiguity as `outcome_unknown`. Require and fingerprint idempotency keys for mutations, persist structured `ToolExecution` outcomes, and return an identical completed result without another upstream request.

### Consequences

- Investigator roles cannot discover or invoke mutation tools.
- Tool inputs cannot choose tenant, credentials, URL, HTTP method, or headers.
- Cross-tenant identifiers are hidden by the tenant-bound simulator credential and audited in the caller's tenant.
- Mutation ambiguity is visible and must be reconciled by later policy/orchestration work.
- Adding a tool requires an explicit schema, permission, fixed adapter, output mapping, and contract tests.
- Tenant credential rotation remains a deployment configuration concern until production identity integration is selected.

## ADR-013: Evaluate Policy from Fresh Authoritative Snapshots

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

Agent proposals and tool results are untrusted, while several invariants span payments, orders, inventory, reservations, and audit history. Policy must reject unsafe prospective actions and independently detect state violations without coupling the control plane to simulator storage.

### Decision

Implement policy as deterministic typed application code. Before mutation, fetch a tenant-authenticated simulator snapshot and evaluate prospective preconditions. After each successful mutation, fetch a new snapshot and continuously reconcile persisted invariant findings. Final verification performs another independent fresh read. If authoritative state is unavailable, deny rather than infer success.

Use stable violation codes with explanation, risk, phase, and resource identity. Track inventory reservations per order so cancelled-order invariants are observable. Configure `HIGH_VALUE_REFUND_THRESHOLD`, defaulting to `100.00`, and require approval only for amounts strictly above it. Approval must bind the current incident to an approved, unexpired request and the exact refund action, payment, and idempotency key.

### Consequences

- Agents cannot override denials, omit checks, or use their own claims as verification evidence.
- The control plane stays behind the simulator HTTP boundary.
- Prospective checks can open findings but only fresh continuous/final evaluation may resolve state findings.
- Snapshot reads add latency to mutations and their availability is a fail-closed dependency.
- The default threshold is local policy configuration, not an autonomous model decision.

## ADR-014: Use Typed LangGraph with a Scripted Model Before Provider Integration

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

The first workflow must prove orchestration, parallel investigation, deterministic policy enforcement, idempotent execution, and independent verification without making correctness depend on a probabilistic provider. Parallel graph nodes must also avoid sharing SQLAlchemy `AsyncSession` instances.

### Decision

Use LangGraph `1.2.20` with a typed shared state composed of strict Pydantic records. Fan the supervisor out to payment, order, and inventory investigators and join all three branches before planning. Give every parallel node its own tenant-scoped database transaction. Use a `ScriptedResolutionModel` that returns the same schema-validated plan shape required from a future provider adapter; it receives structured evidence and emits actions, root causes, and verification criteria without private reasoning.

Keep policy and permissions outside the scripted model. Stop the graph on policy denial, approval requirement, execution ambiguity, or failed verification. The verifier must make fresh read-tool calls and run final authoritative invariants before resolving an incident.

### Consequences

- Graph topology and state merging are deterministic and directly testable.
- The first scenario uses the same tools, policy, idempotency, persistence, and verification boundaries intended for a future model.
- Separate node transactions make actual parallel investigation safe, at the cost of not having one graph-wide database transaction.
- ADR-016 later introduced the provider-neutral adapter; persistent graph checkpointing remains future work.
- LangGraph introduces transitive LangChain runtime packages; no LangSmith service or credentials are required.

## ADR-015: Project Persisted Operations State and Stream It with Authenticated SSE

- **Status:** Accepted
- **Date:** 2026-11-09

### Context

The first console needs live incident progress without reading simulator storage, trusting agent claims, exposing hidden reasoning, or allowing client-selected tenant identity. Native `EventSource` cannot attach the local bearer header and putting credentials in a query string would leak them into URLs and logs.

### Decision

Expose narrow control-plane operations routes authenticated by synthetic, configuration-bound bearer principals for local development. Derive tenant and actor only from that principal. Persist scenario/incident correlation and require an idempotency key for launch. Build incident detail from control-plane records plus fresh tenant-authenticated simulator reads. Stream the same validated detail projection as server-sent events and consume it with streaming `fetch`, retaining authorization in the header.

Run deterministic orchestration as a supervised in-process task for this phase and retain task references for graceful shutdown. Render only structured evidence, findings, actions, policy/invariant results, tool outcomes, and verifier observations. Use React Flow for topology and Playwright against the complete stack.

### Consequences

- Browser projections have the same tenant and authorization boundary as ordinary reads.
- No token appears in the SSE URL, and no private model reasoning enters the API contract.
- The UI reflects authoritative and persisted facts instead of maintaining a second workflow state store.
- In-process tasks are not durable across API process loss; persistent graph checkpoints/workers remain Phase 2 work.
- Synthetic bearer tokens are local-only and must be replaced before production deployment.
- SSE is one-way by design; approvals and other interactive operations will use explicit idempotent HTTP commands.

## ADR-016: Use a Provider-Neutral Structured-Model Boundary

- **Status:** Accepted
- **Date:** 2026-11-10

### Context

Phase 2 needs real model-backed supervision, investigation, and planning without making safety or normal tests depend on an external provider. Model output remains untrusted, investigators must not gain mutations, provider failures need bounded behavior, and operators need usage/cost visibility without retaining hidden reasoning.

### Decision

Define a narrow asynchronous provider protocol that accepts a versioned prompt, structured input, and a strict Pydantic output type. Keep a deterministic scripted provider as the default and add an OpenAI Responses API implementation over the existing `httpx` dependency. Request strict JSON-schema output with storage disabled. Do not send tools to any model request; invoke investigator read tools in application code and compile planner action names into exact typed mutations deterministically.

Configure provider, model, timeout, attempt count, retry bounds, endpoint, API key, and explicit per-token cost rates through validated environment variables. Retry bounded transient transport, rate-limit, and provider failures with jitter and `Retry-After`; fail closed for quota, authentication, refusal, or invalid output. Store structured decisions plus provider/model, prompt version/hash, response ID, attempts, token counts, latency, and estimated cost in `AgentRun`, never API keys or private reasoning.

### Consequences

- Normal unit, integration, browser, and scripted runtime paths require no provider key or network access.
- OpenAI is opt-in and configuration fails at startup if selected without a key.
- Prompt changes require a new `name.vN` file and are attributable by identifier and content hash.
- Pricing is deployment configuration and defaults to zero rather than embedding rates that can become stale.
- Provider recommendations cannot bypass role permissions, typed tool schemas, policy, approvals, idempotency, execution, or independent verification.
- Live provider tests remain an explicit, non-gating compatibility suite.

## ADR-017: Persist Workflow Checkpoints and Control State in PostgreSQL

- **Status:** Accepted
- **Date:** 2026-11-10

### Context

In-process background tasks lose graph position on API restart. Restarting a whole workflow repeats work and risks duplicate external mutation at the executor boundary. ResolveAI also needs operator controls, bounded recovery, and inspectable historical state without adding infrastructure that has no other current use.

### Decision

Use LangGraph's PostgreSQL checkpointer with synchronous durability after every graph superstep. Keep an application-owned `workflow_runs` row for trusted inputs, tenant/actor ownership, lease, deadline, retry budget, checkpoint pointer, controls, and terminal status. Prefix checkpoint thread IDs with the trusted tenant and force RLS on LangGraph-owned tables. Use an explicit serializer type allow-list with no pickle fallback. Do not automatically retry executor mutations. Expose checkpoint replay only as read-only reconstruction.

### Consequences

- A replacement API/worker resumes from the last durable checkpoint rather than restarting the graph.
- Process loss after a successful mutation resumes at the next node; existing idempotency remains defense in depth.
- PostgreSQL remains the single coordination dependency, so Redis is still unjustified.
- Startup recovery is limited to principals in local authenticated configuration. A production worker identity and tenant-discovery mechanism remains necessary before production deployment.
- LangGraph tables are package-managed and excluded from Alembic autogeneration; `make migrate` applies their setup, RLS, and grants.

## ADR-018: Pause Durable Workflows at an Exact-Plan Human Approval Boundary

- **Status:** Accepted
- **Date:** 2026-11-11

### Context

High-risk execution cannot rely on a model's risk label or an in-memory prompt. Approvers need a stable plan to review, authorization and expiry must survive process restart, and no action may run while a decision is pending. A decision record alone is insufficient if its history can be rewritten or if workflow resume restarts completed nodes.

### Decision

Evaluate destructive actions, high-value refunds, low-confidence plans, incomplete evidence, and policy exceptions in deterministic code. At the policy node, persist one tenant-scoped pending request containing stable risk reasons, expiry, plan version, and canonical plan hash, append a request event, and checkpoint with executor as the next node. Pause the application-owned workflow run before executor.

Allow only active tenant users with `approver` or `admin` role to approve, reject, or request changes. Serialize decisions with a row lock, reject expired or stale-plan requests, and append every transition to an immutable approval audit table protected from application update/delete. Approval resumes the same checkpoint after extending the workflow deadline; rejection or request-changes cancels the current run and routes the incident to review. Revalidate status, plan hash, and expiry in executor immediately before mutation.

### Consequences

- No model, request body, or workflow caller can grant approval or select a tenant identity.
- PostgreSQL stores the request, history, control row, and graph checkpoint, so an API restart does not lose the boundary.
- The same immutable plan cannot execute before approval, after rejection, or after expiry.
- Request-changes closes the current workflow and plan; automatic plan revision and resubmission are future product work.
- Expiry is enforced on decision and execution paths. A scheduler that proactively marks untouched expired inbox records is not currently required.

## ADR-019: Keep Grounded Hybrid Retrieval in Tenant-Scoped PostgreSQL

- **Status:** Accepted
- **Date:** 2026-11-11

### Context

Agents need current policies, recovery runbooks, service contracts, historical outcomes, and tenant rules without turning retrieved prose into authority. The platform already relies on PostgreSQL and needs strict tenant/effective-date filtering, inspectable citations, deterministic local tests, and no additional unexercised infrastructure.

### Decision

Store immutable source versions and bounded chunks in PostgreSQL. Enable pgvector alongside generated English `tsvector` columns, filter tenant/category/JSON metadata/effective windows before ranking, select the latest eligible version per source, and combine lexical and cosine ranks using reciprocal-rank fusion. Use a credential-free deterministic hash embedding for the current local baseline behind a narrow embedding protocol.

Hash normalized document and chunk content with SHA-256. Replaying identical source/version content is idempotent; changed content under the same version is rejected. Persist the sources used by each agent run, including source/version, excerpt, and scores. Mark every retrieved item as untrusted data, prohibit instructions in the model envelope, and keep deterministic authorization, policy, approval, execution, and verification unchanged.

### Consequences

- Tenant row-level security, composite foreign keys, and explicit predicates protect both knowledge and citation rows.
- PostgreSQL remains the only data dependency; Redis and an external vector store remain unjustified.
- Deterministic embeddings make tests repeatable and credential-free but are not claimed to provide production-grade semantic quality. A future provider can replace them without changing the storage contract.
- Conflicting active refund policies are surfaced as structured conflicts and must be resolved deterministically before action.
- Retrieved prompt injection remains visible as evidence but has no executable or policy authority.

## ADR-020: Separate Evaluation Definitions from Authoritative Scenario Adapters

- **Status:** Accepted
- **Date:** 2026-11-11

### Context

The evaluation catalog must cover a broad, difficult incident matrix before every domain-specific remediation workflow exists. Treating a YAML definition as executable code or pretending that arbitrary initial-state JSON created authoritative business records would weaken simulator truthfulness. Branching on scenario IDs would also encourage prompt and runtime tuning to individual tests.

### Decision

Require each strict scenario definition to declare a typed `authoritative` or `declarative` execution mode. Authoritative mode may invoke only a registered typed operation adapter and currently supports `payment.capture`. Declarative mode persists the immutable definition, initial-state snapshot, deterministic seeded fault effects, and expected evaluation target in the tenant-scoped audited run without creating unsupported business records.

Select behavior from execution mode and typed operation, never from scenario ID. Keep prompts independent of the catalog. Validate non-empty expected state, required and forbidden actions, invariants, approval requirements, and evaluation limits for both modes. Run every definition through the authenticated simulator start/inspect API in tests.

### Consequences

- The 22-case catalog is usable for deterministic evaluation design without falsely claiming 22 end-to-end remediation workflows.
- Adding an authoritative scenario requires a domain-owned adapter and authoritative state assertions; changing YAML alone cannot grant mutation capability.
- Scenario-specific prompt branches remain prohibited.
- Declarative runs are durable and auditable but do not prove the expected final state was achieved; workflow support remains explicit in `BUILD_STATE.md`.

## ADR-021: Withhold Evaluation Targets and Keep Model Judging Subjective

- **Status:** Accepted
- **Date:** 2026-11-11

### Context

Comparing orchestration designs requires repeatable seeds, inspectable metrics, and an honest distinction between authoritative simulator execution and the declarative contracts that currently make up most of the catalog. Giving a subject expected state or action rules would leak the answer. Using a model to judge state correctness would also weaken the deterministic safety boundary and make CI credential-dependent.

### Decision

Define a pluggable evaluation-system protocol. Pass subjects only initial facts, scenario family/difficulty, triggering event, seeded active faults, and approval need. Keep expected state, required/forbidden actions, invariants, and limits private to a deterministic grader. Package four capability-based, credential-free reference subjects and label their environment `deterministic_contract_state` until a scenario has an authoritative adapter.

Derive each run seed from the base seed, scenario, repetition, and system; record fault and dataset fingerprints. Emit strict JSON plus flat CSV and compare only compatible dataset/system sets. Gate regressions on deterministic quality rates by default. Allow a structured provider-backed judge to score explanation clarity only; its score can never affect resolution success or any state/action/invariant grade.

### Consequences

- Normal benchmarks and CI require no model key and can reproduce decisions and fault plans.
- Reports remain honest about contract simulation versus authoritative state execution.
- Latency, tokens, and cost are captured but are not default correctness regression gates.
- Future authoritative adapters can implement the same subject protocol without changing report schemas or grading ownership.

## ADR-022: Treat Invariant Safety as a Temporal Workflow Property

- **Status:** Accepted
- **Date:** 2026-11-11

### Context

A verifier that inspects only final state can label a workflow successful after it temporarily violated a business invariant and later repaired the visible snapshot. That is unacceptable for duplicate financial effects, negative inventory, cross-tenant state, or other irreversible safety breaches. Chaos results also need to distinguish recovery from containment rather than equating completion with success.

### Decision

Retain the phases in which every persisted invariant violation was observed. Continuous post-mutation observations add `continuous` to that history; later final evaluation may resolve the current violation but cannot delete its execution history. Independent verification requires both a clean fresh final evaluation and no violation ever observed during execution. Any execution-time violation routes the incident to review.

Maintain an executable chaos matrix whose cases each define injected failure, recovery assertion, safety assertion, pytest targets, and criticality. Generate deterministic JSON and Markdown reports with recovery, safety-containment, invariant-safety, and critical-failure metrics. Tests, not agent claims, supply the evidence for those metrics.

Bound agent tool inputs before validation or dispatch and cap simulator read retry configuration at five. Continue to avoid automatic retry of mutations with unknown outcome.

### Consequences

- A repaired end snapshot cannot conceal an unsafe execution path.
- Historical violations remain tenant/incident scoped and queryable after resolution of their current status.
- Existing successful workflows gain a fifth verifier check without changing their action plan.
- Chaos report success means all documented recovery and safety assertions ran and passed; it does not mean every possible production failure has been tested.
- The current input limits are platform defaults and may later become measured configuration, but agents cannot increase them per call.

## ADR-023: Standardize on OpenTelemetry and Evaluation-Derived Benchmark Projections

- **Status:** Accepted
- **Date:** 2026-11-12

### Context

Workflow incidents cross HTTP, durable graph nodes, model providers, tenant-bound tools, and simulator calls. Request-only logging could not reconstruct that path, and dashboard charts built from static constants would drift from the reproducible evaluation runner. Local development must remain dependency-light and credential-free.

### Decision

Use a shared OpenTelemetry SDK in the API and simulator with optional OTLP-over-HTTP export. Preserve or generate UUID correlation IDs at ingress, use the incident UUID as the durable workflow correlation ID, and forward it with W3C trace context on simulator calls. Wrap HTTP, workflow-node, provider, tool, and evaluation boundaries in spans. Bind the same structured identifiers and outcome/latency/retry/token/cost/invariant fields into JSON logs. Do not export prompts, hidden reasoning, secrets, or unnecessary business payloads.

Build the benchmark API by executing the existing seeded evaluation runner for the selected filters and aggregating its typed results. Return explicit metric definitions, empty/partial status, per-agent measures, scenario outcomes, and structured trace events. Keep the contract-state label and authoritative-state limitations visible. Require authentication even though the current benchmark catalog contains no tenant business records.

### Consequences

- Operators can join request, workflow, agent, tool, simulator, and evaluation telemetry by correlation and trace IDs.
- No collector, metrics database, Redis service, or separate analytics store is required for local development; an OTLP endpoint can be added by deployment configuration.
- Dashboard values cannot silently diverge from evaluator output, but an unfiltered request executes the current small deterministic catalog and is not yet a precomputed analytics pipeline.
- Scripted baseline costs remain honestly zero when price rates are zero.
- Structured trace replay remains safe to display because it contains declared stages and outcomes, not model chain-of-thought.

## Open Decisions

These are intentionally unresolved and must be decided when their exact task is active:

1. Authentication approach beyond synthetic local development.
2. Dedicated production worker identity, tenant discovery, and deployment topology.
3. Tenant-specific thresholds plus approval revocation semantics beyond status/expiry.
4. Audit and idempotency retention periods.
