# ResolveAI Build State

Last updated: 2026-11-11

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

## Current Repository State

- Status: the Phase 1 vertical slice, Phase 2 provider-neutral model boundary, and durable workflow recovery are **Implemented** and **Verified**. The broader four-scenario initial release remains **Planned**.
- Database head: `8f31c6d2a4b0`, adding tenant-scoped durable workflow control state. LangGraph checkpoint tables are package-managed and initialized by `make migrate`.
- Complete stack: PostgreSQL, API, simulator, and web reach healthy state under Docker Compose.
- Operations authentication: synthetic local bearer principals map to fixed tenant/actor identities; this is not production authentication.
- Live updates: authenticated SSE-over-fetch keeps credentials in headers and streams validated incident-detail projections.
- Redis: absent because no implemented workflow uses it.
- Workflow runtime: PostgreSQL checkpoints plus a `workflow_runs` lease/control record. Replay is read-only and can never re-execute mutations.
- Model runtime: `LLM_PROVIDER=scripted` by default; `openai` is opt-in and requires `OPENAI_API_KEY`. Provider pricing rates default to zero and must be configured for meaningful cost estimates.
- Git: current work is on branch `phase-2/duplicate-webhook`; completed prompt work is committed before handoff.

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
# one capture, one active linked order, one sent notification, 4/4 verifier
# checks, and zero projected or open persisted invariant violations.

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

## Known Issues and Open Risks

- Synthetic local bearer credentials are not a production identity, session, rotation, or authorization design.
- The API process currently hosts the coordinator. Production deployment still needs a dedicated worker identity/tenant-discovery design, although checkpoint and lease semantics are already durable.
- SSE clients receive current projections but do not yet implement resumable event IDs; reconnect falls back to a fresh detail read.
- Scenario-launch correlation is durable and idempotent for normal replay, but simultaneous first submissions with the same new key are not covered by a dedicated concurrency test.
- The implemented prompts and deterministic action compiler support only payment-captured/order-missing; the remaining incident scenarios need their own versioned schemas/prompts and deterministic compilers.
- OpenAI compatibility is covered by mocked HTTP tests. The opt-in live-model test was not executed because no API key was supplied.
- Estimated model cost is only as accurate as the deployment-provided input/output rates; defaults are deliberately zero.
- The console has been visually inspected at a desktop viewport; a persistent release screenshot, formal accessibility automation, and cross-browser/mobile visual baselines remain future work.
- The pinned Playwright image is large and requires external registry access on its first build.
- Idempotency and audit retention periods remain undecided.

## Exact Next Task

Implement the duplicate-webhook scenario end to end through the scenario catalog, deterministic orchestration, independent verifier, operations API projection, console, and authoritative tests. Replayed delivery must remain observable while producing exactly one business effect.

## Completion Criteria for the Next Task

- A versioned duplicate-webhook YAML scenario declares initial state, duplicate delivery fault, required/forbidden actions, invariants, and execution limits.
- The provider-neutral workflow investigates duplicate receipts and applies at most one intended business effect using existing tenant, permission, policy, audit, and idempotency boundaries.
- Independent verification reads authoritative simulator state and proves both duplicate observability and single-effect convergence.
- Operations projections and the console accurately render the new scenario without exposing private reasoning.
- Backend, frontend, and Playwright coverage passes and this build state records exact observed results.
