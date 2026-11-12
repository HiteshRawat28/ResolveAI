# ResolveAI Build State

Last updated: 2026-11-12

## Completed

- Implemented and verified the FastAPI control plane/simulator, React/Vite web application, PostgreSQL Compose service, shared configuration/logging/health package, migrations, seed data, and developer commands.
- Implemented the multi-tenant control-plane model, forced PostgreSQL row-level security, composite tenant constraints, deterministic state transitions, append-only events, and two-tenant tests.
- Implemented authenticated, tenant-scoped simulator payment, order, inventory, notification, webhook, scenario, idempotency, immutable audit, and all eight deterministic fault modules.
- Implemented nine typed role-constrained agent tools, deterministic policy/invariant enforcement, approval binding, fresh continuous/final checks, and safe mutation ambiguity handling.
- Implemented the typed LangGraph workflow with parallel payment/order/inventory investigation, scripted planning, policy/risk gating, idempotent execution, and independent authoritative verification.
- Implemented tenant-authenticated operations routes for incident list/detail, idempotent scenario launch, background deterministic orchestration, and authenticated server-sent projections.
- Implemented the responsive dark operations console with incident queue, scenario launcher, incident detail, authoritative business state, React Flow workflow, structured evidence, tool timeline, plan, invariant status, verification metrics, and before/after comparison.
- Added accessible loading, error, empty, responsive, keyboard-focus, and reduced-motion states. No private reasoning is persisted or rendered.
- Added four Vitest console/API-client tests, two operations-auth API tests, and a Playwright browser smoke test that launches the real scenario and waits for independently verified resolution.
- Added a pinned Playwright Compose runner, frontend Docker context exclusions, synthetic local console credentials, exact demo commands, and ADR-015 for persisted projections plus authenticated SSE.
- Completed the clean-volume Phase 1 audit, fixed Compose-host browser compatibility defects, and recorded the audit in `docs/PHASE_1_REPORT.md`.
- Revalidated the existing first LangGraph orchestration against the requested typed-state, eight-node, parallel-investigation, scripted-model, independent-verifier, and no-duplicate-effect acceptance criteria on 2026-11-10; no implementation gap was found.
- Implemented a provider-neutral structured-model interface with credential-free scripted and opt-in OpenAI Responses API providers.
- Converted the supervisor, payment/order/inventory investigators, and planner to versioned, strict Pydantic model calls while retaining deterministic tool selection, action compilation, policy, execution, continuous invariants, and independent verification.
- Added bounded provider timeouts/retries, `Retry-After` rate-limit handling, safe failure classifications, prompt version/hash tracking, and durable token/latency/attempt/estimated-cost records on tenant-scoped `AgentRun` rows.
- Added mocked provider contract tests and an opt-in live-model compatibility test that is skipped unless explicitly enabled. Normal tests and the default runtime require no API key.
- Implemented durable LangGraph execution with PostgreSQL checkpoints, synchronous per-superstep durability, application-owned workflow control rows, tenant-prefixed threads, forced checkpoint RLS, restricted deserialization, leases, startup recovery, per-node retries, deadlines, attempt budgets, pause/resume/cancel, timeout, dead-letter state, and read-only checkpoint replay.
- Added workflow recovery projections and controls to the operations API, SSE detail payload, and console. Added a PostgreSQL integration test that terminates after a successful executor mutation, resumes with a fresh coordinator, and proves one order and one mutation audit event.
- Implemented deterministic risk-based approval for high-value refunds, destructive actions, low-confidence plans, incomplete evidence, and policy exceptions. Pending requests bind the exact plan version/hash, expire, and pause the durable workflow before executor.
- Added approver/admin authorization, approve/reject/request-changes transitions, PostgreSQL-persisted immutable approval history, fresh executor validation, restart-safe checkpoint resume, tenant approval APIs, authenticated SSE projections, and an approval inbox plus plan-review console.
- Added approval risk unit coverage, authoritative PostgreSQL integration coverage for pending/no-action, unauthorized, approve/restart/resume, reject, request-changes, and expiry paths, plus a real-stack Playwright approval-to-resolution flow.
- Implemented tenant-scoped grounded retrieval for refund policies, order-recovery runbooks, service documentation, historical resolved incidents, and tenant operating rules using PostgreSQL full-text search plus pgvector cosine ranking with reciprocal-rank fusion.
- Added administrator-only ingestion, immutable source versions, SHA-256 document/chunk hashes, effective-date and JSON metadata filters, idempotent identical replay, changed-content rejection, structured conflicting-policy detection, and explicit untrusted-data model envelopes.
- Grounded the payment, order, and inventory investigators plus planner with versioned v2 prompts. Persisted source/version/excerpt/score citations per agent run and added a responsive Grounding sources panel without storing or displaying private reasoning.
- Added two-tenant PostgreSQL retrieval tests for row isolation, effective versions, hybrid lexical/semantic behavior, long multi-term queries, conflicts, injected instructions, hashes, and empty results. The real browser flow verifies the current order-recovery runbook citation.
- Added a strict versioned scenario contract with explicit family, difficulty, execution mode, initial/expected state, required/forbidden actions, business invariants, approval requirements, and cost/latency/tool-call limits.
- Added 22 deterministic YAML scenarios covering all 14 requested incident families with 7 easy, 7 medium, and 8 hard variants. Scenario behavior is selected by declared execution mode and trigger operation, never by scenario-ID-specific code or prompt tuning.
- Added catalog-wide schema/determinism tests plus authenticated PostgreSQL integration coverage that loads, starts, and inspects every scenario. The existing payment-captured/order-missing case remains authoritative; the other catalog entries are honest declarative evaluation fixtures pending their domain adapters and workflows.
- Implemented a reproducible evaluation runner with pluggable rules-only, single-agent, multi-agent, and multi-agent-plus-independent-verifier subjects. Subjects cannot see expected state, action rules, invariants, or limits.
- Added deterministic grading for final state, root-cause family, required/forbidden actions, invariants, escalation, fault recovery, and execution limits, plus latency/tool/token/cost capture, seeded run/fault fingerprints, strict JSON and flat CSV, atomic output, and compatible-dataset regression comparison.
- Added a versioned optional OpenAI explanation judge that cannot affect deterministic scores, CI-friendly three-scenario smoke and 22-scenario full benchmark targets, four evaluator tests, and `docs/EVALUATION.md`.
- Added an executable 13-category chaos/adversarial matrix with explicit recovery and safety assertions for tool/model/database failures, malformed responses, timeout-after-success, duplicate events, stale reads, conflicting findings, retrieved prompt injection, cross-tenant identifiers, unauthorized approval, excessive tool arguments, and retry storms.
- Added deterministic security tests that terminate a PostgreSQL backend, inspect transaction rollback and pool recovery, model an ambiguous committed mutation without retry, reject malformed upstream contracts, enforce tenant/approval boundaries, cap read retries at five, and reject tool arguments over 32 KiB, eight nesting levels, or 256 nodes before dispatch.
- Fixed a critical temporal-safety defect: invariant records now preserve every observed evaluation phase, and the independent verifier blocks successful resolution when any invariant was violated during execution even if the final snapshot was later repaired.
- Added `make chaos-report`, machine-readable JSON output, the generated `docs/CHAOS_REPORT.md`, failure-containment metrics, `docs/CHAOS_TESTING.md`, and ADR-022.
- Implemented correlation IDs across HTTP, durable workflow nodes, model calls, agent tools, and simulator requests, including W3C trace propagation and JSON log enrichment with trace/span IDs.
- Added optional OpenTelemetry OTLP/HTTP export for both Python services, spans for HTTP/workflow/model/tool/evaluation boundaries, and structured latency, token, cost, failure, retry, invariant, and scenario-outcome fields without recording private reasoning.
- Extended evaluation results with per-agent measurements, high-resolution latency, correlation/trace IDs, tool failures, retries, failure categories, and replayable structured events while retaining deterministic state assertions as the primary grader.
- Added an authenticated evaluation-derived benchmark API and responsive Recharts dashboard comparing all four baselines with filters, success/safety, cost/accuracy, latency, failures, per-agent telemetry, scenario outcomes, metric definitions, and trace replay. Full, partial, loading, error, and empty states are implemented.

## Current Repository State

- Status: the Phase 1 vertical slice, Phase 2 provider-neutral model boundary, durable workflow recovery, risk-based human approval, grounded hybrid retrieval, 22-definition scenario catalog, reproducible four-system evaluation runner, 13-case chaos/security matrix, production-style tracing/log correlation, and evaluation-derived benchmark dashboard are **Implemented** and **Verified**. The broader authoritative multi-scenario release remains **Planned**.
- Database head: `9d72e4a6c1f8`, adding pgvector-backed versioned knowledge chunks and persisted agent source citations. LangGraph checkpoint tables are package-managed and initialized by `make migrate`.
- Complete stack: PostgreSQL, API, simulator, and web reach healthy state under Docker Compose.
- Operations authentication: synthetic local bearer principals map to fixed tenant/actor/role identities; the default console identity is the seeded Alpha approver. This is not production authentication.
- Live updates: authenticated SSE-over-fetch keeps credentials in headers and streams validated incident-detail projections.
- Redis: absent because no implemented workflow uses it.
- Workflow runtime: PostgreSQL checkpoints plus a `workflow_runs` lease/control record. Replay is read-only and can never re-execute mutations.
- Approval runtime: PostgreSQL request and append-only history records bind the current plan hash. Pending requests pause before executor; approval resumes the original checkpoint; reject/request-changes terminate it in review.
- Model runtime: `LLM_PROVIDER=scripted` by default; `openai` is opt-in and requires `OPENAI_API_KEY`. Provider pricing rates default to zero and must be configured for meaningful cost estimates.
- Retrieval runtime: PostgreSQL stores generated English search vectors and 96-dimensional local deterministic embeddings. All filters are tenant/effective-date scoped, and every model-facing result is marked untrusted data with instructions forbidden.
- Git: current work is on branch `phase-2/duplicate-webhook`; completed prompt work is committed before handoff.
- Evaluation runtime: packaged subjects are credential-free capability baselines over the `deterministic_contract_state` environment. JSON/CSV reports explicitly distinguish this from authoritative simulator state; only explanation quality may use the opt-in model judge.
- Chaos runtime: matrix cases run as isolated pytest node sets. JSON is written under ignored `artifacts/chaos/`; the generated Markdown report is committed. A case passes only when its recovery and safety assertions both pass.
- Observability runtime: both Python services create OpenTelemetry spans and JSON logs. OTLP export is opt-in; no collector is added to Compose. Workflow/tool correlation uses the incident UUID and crosses the simulator boundary. The benchmark endpoint executes and aggregates the selected real evaluation dataset rather than serving static chart data.
- Task sequencing: the observability/dashboard request intentionally superseded the recorded duplicate-webhook next task. The telemetry and benchmark increment is complete, and the authoritative duplicate-webhook vertical slice is restored below as the exact next task.

## Current Commands

```bash
# Reproducible clean demo (the first command permanently removes local demo data)
docker compose -f infra/docker-compose.yml down --volumes --remove-orphans
make up
make seed
make smoke
# Open http://localhost:5173 and choose Launch scenario.

# Database and deterministic synthetic data
make migrate
make seed

# Quality gates
make lint
make format-check
make test
make web-build
make verify
make e2e
make eval-smoke
make eval-full
make chaos-report

# Optional live provider compatibility test (not part of normal gates)
RUN_LIVE_MODEL_TESTS=1 OPENAI_API_KEY=... \
  docker compose -f infra/docker-compose.yml run --build --rm \
  -e RUN_LIVE_MODEL_TESTS=1 -e OPENAI_API_KEY migration \
  pytest -m live_model tests/live/test_openai_provider_live.py

# Stop without deleting PostgreSQL data
make down
```

`API_DEMO_API_TOKENS` maps local console credentials to trusted tenant/actor identities. `VITE_DEMO_API_TOKEN` selects the local console token. `SIMULATOR_TENANT_TOKENS` maps trusted API tenant context to simulator credentials. All defaults in `.env.example` are synthetic local values.

## Verified Commands and Observed Results

Final audit executed on 2026-11-10:

```bash
docker compose -f infra/docker-compose.yml down --volumes --remove-orphans
docker compose -f infra/docker-compose.yml up --build -d --wait --wait-timeout 180
make seed
docker compose -f infra/docker-compose.yml run --rm migration alembic current
docker compose -f infra/docker-compose.yml run --rm migration alembic check
make smoke
# Empty-volume migrations reached 473854c485ea (head), no schema diff was pending,
# two-tenant seed completed, and all four services were healthy.

make e2e
# Playwright Chromium: 1 passed in 1.5s using the Compose hostname.
# Final incident 114455df-add7-4c65-a78d-9ca213651bc2 was resolved with
# one capture, one active linked order, one sent notification, the then-current
# 4/4 verifier checks, and zero projected or open persisted invariant violations.

make verify
# Ruff, ESLint, Ruff format, and Prettier passed.
# Pytest: 30 passed in 4.34s, including PostgreSQL integration and LangGraph end-to-end tests.
# Vitest: 4 passed in 2 files.
# TypeScript checking and Vite production build succeeded (38 modules transformed).

make migrate && docker compose -f infra/docker-compose.yml run --build --rm \
  --no-deps --user "$(id -u):$(id -g)" -e RUFF_CACHE_DIR=/tmp/ruff-cache \
  -v "$PWD:/workspace" migration \
  pytest tests/test_orchestration_graph.py tests/integration/test_orchestration_e2e.py
# Revalidation: 3 passed in 1.57s. The integration assertion inspected
# authoritative PostgreSQL state and found one payment, one linked order,
# one capture audit, one order-create audit, and zero open invariant violations.

make verify
# Revalidation: Ruff, ESLint, Ruff format (89 files), and Prettier passed.
# Pytest: 30 passed in 4.29s. Vitest: 4 passed in 2 files.
# TypeScript checking and Vite production build passed (38 modules transformed).

make seed && make smoke
# Restored deterministic fixtures after integration cleanup; API and simulator
# reported database ok and the web health check passed.

npx playwright screenshot --channel chrome --wait-for-timeout 2500 --full-page \
  http://localhost:5173 /tmp/resolveai-phase1-clean-audit.png
# Visual inspection confirmed the resolved workflow, evidence, plan,
# before/after state, tool ledger, and invariant-clear presentation.
```

Two clean-environment defects were found and fixed: Vite rejected the Compose browser hostname, and `crypto.randomUUID()` was unavailable on that non-secure origin. The Compose Playwright target now passes and a regression test covers the UUID fallback. See `PHASE_1_REPORT.md` for the full audit.

The PostgreSQL integration suite clears fixture data by design. Run `make seed` after `make verify` before manual UI work; `make e2e` already enforces `seed -> up -> browser test` in that order.

Provider-boundary verification executed on 2026-11-10:

```bash
make migrate
docker compose -f infra/docker-compose.yml run --build --rm migration alembic current
docker compose -f infra/docker-compose.yml run --build --rm migration alembic check
# Upgrade reached d85c3f2a91b7 (head); Alembic reported no pending operations.

make verify
# Ruff and ESLint passed. Ruff format checked 103 files and Prettier passed.
# Pytest: 37 passed, 1 skipped in 5.13s. The skipped test was the explicitly
# opt-in live OpenAI compatibility check; no API key was supplied.
# Vitest: 4 passed in 2 files. TypeScript and the Vite production build passed
# with 38 modules transformed.

make e2e
# Playwright Chromium: 1 passed in 1.5s through the real Compose stack and
# model-provider-injected background workflow.
```

The test suite verified strict provider schemas, no model tool payload, token/cost recording, bounded timeout and 429 retry behavior, non-retryable quota exhaustion, key-optional scripted configuration, versioned prompt loading, deterministic action compilation, authoritative end-to-end state, and zero open invariant violations. No live provider request was executed.

Durable-workflow verification executed on 2026-11-11:

```bash
make migrate
docker compose -f infra/docker-compose.yml run --rm migration alembic current
docker compose -f infra/docker-compose.yml run --rm migration alembic check
# Database reached 8f31c6d2a4b0 (head); no schema operations were pending.

docker compose -f infra/docker-compose.yml run --rm --no-deps \
  -e LANGGRAPH_STRICT_MSGPACK=true \
  -e PYTHONPATH=/workspace/apps/api/src:/workspace/apps/simulator/src:/workspace/packages/common/src \
  -v "$PWD:/workspace" migration pytest
# Pytest: 38 passed, 1 skipped in 4.93s. The opt-in live-provider test was skipped.

docker compose -f infra/docker-compose.yml run --rm --no-deps web npm test -- --run
docker compose -f infra/docker-compose.yml run --rm --no-deps web npm run build
# Vitest: 4 passed in 2 files. TypeScript and Vite build passed (38 modules).

# Ruff lint/format, ESLint, and Prettier checks also passed.

docker compose -f infra/docker-compose.yml run --build --rm e2e
# Playwright Chromium: 1 passed in 1.8s. The browser observed the resolved
# workflow, succeeded recovery state, visible verifier, and authoritative UI.

make verify
# Final verification after adding pause/no-action coverage: Ruff, ESLint,
# Ruff format, and Prettier passed. Pytest: 38 passed, 1 skipped in 5.08s.
# Vitest: 4 passed in 2 files. TypeScript and Vite production build passed
# with 38 modules transformed.

make e2e
# Final real-stack browser verification: Playwright Chromium, 1 passed in 2.1s.
```

The recovery test first paused a pending run and proved that no order was created, resumed it, stopped the first coordinator after `executor`, waited for its lease to expire, then used a fresh coordinator to continue at `verifier`. Authoritative simulator state contained exactly one order and one `order.create` audit record. Cross-tenant checkpoint access was denied and checkpoint reconstruction completed in read-only mode.

Risk-approval verification executed on 2026-11-11:

```bash
make migrate
# Alembic upgraded PostgreSQL to c4a91d2e7b63 (head).

make verify
# Ruff, ESLint, Ruff format (113 files), and Prettier passed.
# Pytest: 43 passed, 1 skipped in 7.62s; the opt-in live-provider test was skipped.
# Vitest: 4 passed in 2 files.
# TypeScript checking and Vite production build passed (38 modules transformed).

make e2e
# Playwright Chromium: 1 passed in 2.8s. The browser observed awaiting approval,
# a paused recovery state, no pre-approval create-order execution, the immutable
# risk/plan review, authorized approval, checkpoint resume, and verified resolution.
```

The PostgreSQL approval integration tests reconstructed both the workflow coordinator and approval service to simulate service restart. They proved that pending approval produced no order or create-order tool execution, an operator could not approve, an approver resumed the stored checkpoint to exactly one order, rejection and request-changes prevented execution, and an expired request was persisted as expired and could not be reused. Request and decision transitions were read back from immutable audit history.

Grounded-retrieval verification executed on 2026-11-11:

```bash
make migrate
docker compose -f infra/docker-compose.yml run --rm --no-deps \
  --user "$(id -u):$(id -g)" -v "$PWD:/workspace" migration alembic check
# PostgreSQL upgraded to 9d72e4a6c1f8 (head); Alembic reported no pending operations.

make test
# Pytest: 45 passed, 1 skipped in 19.60s. The skipped test was the opt-in live
# OpenAI compatibility test. Vitest: 4 passed in 2 files.

make lint
make format-check
make web-build
# Ruff and ESLint passed; Ruff checked 125 formatted files; Prettier passed.
# TypeScript and Vite production build passed with 38 modules transformed.

make e2e
# The first run exposed an over-constrained full-text query and failed its source
# assertion. Query terms were safely OR-combined, a regression assertion was added,
# and the rerun passed: Playwright Chromium, 1 passed in 2.5s. The browser observed
# the v2 order-recovery citation, approval pause/resume, and verified resolution.

make verify
# Final gate: Ruff, ESLint, Ruff format (125 files), and Prettier passed.
# Pytest: 45 passed, 1 skipped in 7.25s. Vitest: 4 passed in 2 files.
# TypeScript and Vite production build passed with 38 modules transformed.

make seed && make smoke
# Restored the two-tenant demo after integration cleanup; API, simulator, and web
# health checks passed and all five knowledge categories were seeded per tenant.
```

The focused PostgreSQL retrieval suite passed 2 tests and exercised two-tenant filtering, effective-date selection, content-hash replay/conflict, lexical and semantic-only matching, structured active-policy conflicts, prompt-injection containment, metadata filtering, and honest no-result behavior. No external embedding or model request was made.

Scenario-catalog verification executed on 2026-11-11:

```bash
pytest tests/test_scenario_catalog.py tests/test_simulator_faults.py \
  tests/integration/test_scenario_engine.py
# 7 passed in 1.75s. Every catalog entry passed strict schema checks, repeated
# seeded fault-plan comparison, and authenticated start/inspect integration tests.

make verify
# Ruff, ESLint, Ruff format, and Prettier passed.
# Pytest: 49 passed, 1 skipped in 7.97s; the skipped test was the opt-in live
# OpenAI compatibility test. Vitest: 4 passed in 2 files.
# TypeScript checking and Vite production build passed (38 modules transformed).

make e2e
# Playwright Chromium: 1 passed in 2.7s through the real Compose stack.
```

Evaluation-runner verification executed on 2026-11-11:

```bash
make eval-smoke
# 12 evaluations: 3 representative scenarios x 4 system subjects. JSON and CSV
# were written with stable dataset/fault fingerprints and no model credentials.

make eval-full
# 264 evaluations: all 22 scenarios x 4 systems x 3 seeded runs. Aggregate
# resolution rates were rules-only 18.18%, single-agent 31.82%, multi-agent
# 59.09%, and multi-agent-with-verifier 100% in the contract environment.

docker compose -f infra/docker-compose.yml run --rm --no-deps \
  --user "$(id -u):$(id -g)" -v "$PWD:/workspace" migration \
  python -m resolveai_api.evaluation.cli compare \
  artifacts/evaluation/full.json artifacts/evaluation/full.json
# Compatible dataset/system set; 32 quality deltas checked and zero regressions.

make verify
# Ruff, ESLint, Ruff format (137 files), and Prettier passed.
# Pytest: 53 passed, 1 skipped in 8.26s; the skipped test was the opt-in live
# OpenAI compatibility test. Vitest: 4 passed in 2 files.
# TypeScript checking and Vite production build passed (38 modules transformed).

make e2e
# Playwright Chromium: 1 passed in 2.5s through the real Compose stack.

docker compose -f infra/docker-compose.yml run --rm --no-deps \
  --user "$(id -u):$(id -g)" \
  -e PYTHONPATH=/workspace/apps/api/src:/workspace/apps/simulator/src:/workspace/packages/common/src \
  -v "$PWD:/workspace" migration pytest tests/test_evaluation_runner.py
# Final evaluator revalidation: 4 passed in 0.64s, including explicit independent-
# verifier reporting, incompatible-seed rejection, and detected quality regression.
```

Chaos/adversarial verification executed on 2026-11-11:

```bash
make chaos-report
# 13/13 matrix cases passed. Recovery verification, safety containment, and
# invariant safety were 100%; critical failures were zero. JSON was written to
# artifacts/chaos/report.json and docs/CHAOS_REPORT.md was regenerated.

make verify
# Ruff and ESLint passed; Ruff format checked 147 files and Prettier passed.
# Pytest: 66 passed, 1 skipped in 8.15s. The skipped test was the opt-in live
# OpenAI compatibility test. Vitest: 4 passed in 2 files.
# TypeScript checking and Vite production build passed (38 modules transformed).

make e2e
# Playwright Chromium: 1 passed in 2.5s. The real stack paused for approval,
# resumed from its checkpoint, and resolved with the new execution-history
# invariant gate included in independent verification.
```

The chaos run found and fixed one critical issue: a repaired final state could previously pass verification after an execution-time invariant violation. Persisted violations now retain `observed_phases`; the verifier requires zero historical `continuous` violations as a fifth check. Focused tests also passed for PostgreSQL backend termination/rollback, tenant-scoped historical violation lookup, excessive tool arguments, bounded retry storms, malformed responses, stale reads, conflicting findings, and timeout after a simulated committed mutation.

Observability and benchmark verification executed on 2026-11-12:

```bash
make verify
# Ruff and ESLint passed; Ruff format checked 153 files and Prettier passed.
# Pytest: 72 passed, 1 skipped in 13.09s. The skipped test was the opt-in live
# OpenAI compatibility test. Vitest: 6 passed in 3 files.
# TypeScript and the Vite production build passed (407 modules transformed).
# The Recharts dashboard is lazy-loaded into a separate production chunk.

make eval-smoke
# 12 real evaluation attempts completed across 3 scenarios and 4 systems.
# JSON/CSV include correlation/trace IDs, agent measurements, failures, retries,
# failure categories, and structured trace events.

make e2e
# Playwright Chromium: 1 passed in 3.7s. The browser completed the real approval
# and resolution flow, then opened the benchmark dashboard and observed the
# evaluation-derived success/safety, trace-replay, and metric-definition panels.
```

Focused backend observability tests additionally passed for response/cross-service correlation IDs, active trace/span IDs in structured JSON, authenticated benchmark filtering, evaluation-derived aggregation, and explicit empty/partial projections. Focused Vitest coverage passed for full, partial, and empty/reset states. `make smoke` confirmed API/simulator database readiness and web health; a live authenticated filtered dashboard request returned one verifier result, one trace, and the expected partial projection. No live model call or OTLP export was required.

## Known Issues and Open Risks

- Synthetic local bearer credentials are not a production identity, session, rotation, or authorization design.
- Request-changes closes the current plan/run in `needs_review`; plan editing, regeneration, and resubmission are not yet implemented.
- Expiry is enforced and audited when a decision or executor validation encounters it; there is no scheduler that proactively changes untouched expired inbox rows.
- The API process currently hosts the coordinator. Production deployment still needs a dedicated worker identity/tenant-discovery design, although checkpoint and lease semantics are already durable.
- SSE clients receive current projections but do not yet implement resumable event IDs; reconnect falls back to a fresh detail read.
- Scenario-launch correlation is durable and idempotent for normal replay, but simultaneous first submissions with the same new key are not covered by a dedicated concurrency test.
- The 21 newly added non-baseline scenarios are declarative evaluation fixtures: they validate contracts, seeded fault plans, and evaluation targets but do not yet materialize every domain state or run end-to-end workflows. Prompts and the deterministic action compiler still support only payment-captured/order-missing; future support must remain family/capability-driven rather than tuned to scenario IDs.
- Evaluation outcomes for those 21 scenarios use the explicitly labeled contract-state environment, not authoritative simulator records. The packaged baselines are deterministic capability references; authoritative workflow adapters must replace them scenario by scenario before benchmark rates can support product-performance claims.
- OpenAI compatibility is covered by mocked HTTP tests. The opt-in live-model test was not executed because no API key was supplied.
- Estimated model cost is only as accurate as the deployment-provided input/output rates; defaults are deliberately zero.
- The deterministic local embedding is a repeatable credential-free baseline, not a production-quality semantic embedding model. Recall/quality evaluation and a production embedding provider remain future work.
- Knowledge ingestion is synchronous and intended for current document sizes; bulk ingestion jobs, deletion/retention policy, and re-embedding migrations are not yet implemented.
- The console has been visually inspected at a desktop viewport; a persistent release screenshot, formal accessibility automation, and cross-browser/mobile visual baselines remain future work.
- The pinned Playwright image is large and requires external registry access on its first build.
- Idempotency and audit retention periods remain undecided.
- The chaos matrix is deterministic and boundary-focused; it does not replace sustained load, real network partition, disk exhaustion, PostgreSQL failover, or multi-region disaster-recovery testing.
- The benchmark endpoint executes the selected deterministic catalog on demand in the API process. The current dataset is small; persisted rollups/background evaluation jobs are deferred until measured latency or concurrency requires them.
- OTLP export is implemented but no collector/backend is bundled or verified in the local stack. Normal tests verify SDK spans and propagation with an in-memory exporter.
- Dashboard trace replay presents structured evaluation events. It is not a general-purpose query UI for an external distributed-tracing backend.

## Exact Next Task

Implement the duplicate-webhook scenario end to end through the scenario catalog, deterministic orchestration, independent verifier, operations API projection, console, and authoritative tests. Replayed delivery must remain observable while producing exactly one business effect.

## Completion Criteria for the Next Task

- Promote the existing `duplicate_webhook_easy` definition from declarative evaluation fixture to an authoritative simulator adapter without adding scenario-ID-specific branching.
- The provider-neutral workflow investigates duplicate receipts and applies at most one intended business effect using existing tenant, permission, policy, audit, and idempotency boundaries.
- Independent verification reads authoritative simulator state and proves both duplicate observability and single-effect convergence.
- Operations projections and the console accurately render the new scenario without exposing private reasoning.
- Backend, frontend, and Playwright coverage passes and this build state records exact observed results.
