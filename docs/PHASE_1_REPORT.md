# ResolveAI Phase 1 Completion Report

Audit date: 2026-11-10

## Result

The payment-captured/order-missing vertical slice is **Verified** from a clean ResolveAI Compose volume. The complete stack starts, migrations and synthetic two-tenant seed data load, the deterministic workflow resolves the scenario, the verifier observes the authoritative simulator state, the console renders the workflow and before/after state, and the backend, frontend, build, and browser suites pass.

This report does not redefine the broader initial-release success criteria in `PROJECT_BRIEF.md`. Duplicate-webhook, inventory-inconsistency, and standalone ambiguous-API-outcome workflows remain **Planned**, so the four-scenario initial release is not complete.

## Implemented Functionality Audited

- PostgreSQL 17 schema at Alembic revision `473854c485ea`, forced tenant row-level security, deterministic two-tenant seed data, and restricted runtime database role.
- Authenticated FastAPI control plane and simulator with health/readiness checks, structured logs, tenant-bound operations, immutable simulator audit events, and mutation idempotency.
- Versioned YAML scenario engine with seeded `timeout_after_success` behavior for payment-captured/order-missing.
- Typed role-constrained tools, deterministic policy/invariant enforcement, and scripted typed LangGraph orchestration.
- Parallel payment, order, and inventory investigation followed by planning, policy/risk evaluation, idempotent execution, and independent verification.
- Authenticated operations API and server-sent projections.
- React operations console with incident list and launcher, authoritative state, React Flow workflow, evidence, plan, tool timeline, invariants, verifier results, and before/after comparison.

## Clean-Environment Procedure

The following commands were executed from the repository root. The first command deletes only ResolveAI Compose resources and its PostgreSQL volume.

```bash
docker compose -f infra/docker-compose.yml down --volumes --remove-orphans
docker compose -f infra/docker-compose.yml up --build -d --wait --wait-timeout 180
make seed
docker compose -f infra/docker-compose.yml run --rm migration alembic current
docker compose -f infra/docker-compose.yml run --rm migration alembic check
make smoke
```

Observed results:

- PostgreSQL, API, simulator, and web reached healthy state.
- All four migrations applied to the empty database.
- Alembic reported `473854c485ea (head)` and no pending upgrade operations.
- Two-tenant synthetic seed data loaded.
- API and simulator readiness returned database `ok`; the web smoke check returned `ok`.

The scenario was first launched through the authenticated operations endpoint with seed `7319` and an explicit idempotency key. The audit then exercised the same launch through the browser using the canonical command below:

```bash
make e2e
```

`make e2e` runs migrations, reloads deterministic seed data, starts the stack, and drives Chromium through scenario launch and verified resolution. Its final incident was `114455df-add7-4c65-a78d-9ca213651bc2` and final scenario run was `0cb3342f-b5ff-43ea-b2f5-f2f89cacd754`.

## Authoritative Final State

The final operations projection and a direct authenticated simulator invariant snapshot agreed:

- incident status: `resolved`;
- injected fault: `timeout_after_success`;
- all eight workflow nodes: `completed`;
- payment `12943be0-aaeb-4daf-8273-9b8f554f92a1`: `captured`, amount `125.00 USD`, capture count `1`, full-refund count `0`;
- exactly one active linked order, `2754ba8a-76ff-4533-89ee-f81a2f716ea1`, status `created`;
- one recovery notification, status `sent`;
- inventory available quantity `10`, reserved quantity `0`, and no active reservations;
- four of four independent verification checks passed; and
- projected invariant violations were empty and the database query for unresolved invariant violations returned `0`.

The verifier used fresh simulator reads. It did not rely on executor or agent claims.

## UI Verification

Playwright verified that the console launched the real scenario, reached `resolved`, and displayed the independent verifier, invariant-clear result, before/after views, and executed order action.

A full-page desktop screenshot was also captured from the running stack and inspected during this audit. It visibly contained the resolved status, all eight workflow nodes, six evidence records, eight tool executions, four passing checks, a clear invariant panel, and the correct before/current state. That audit image was temporary and is not a versioned product artifact.

## Test and Build Results

The final commands and observed results were:

```bash
make verify
# Ruff lint: passed
# ESLint: passed
# Ruff format check: 88 files already formatted
# Prettier: passed
# pytest: 30 passed in 4.34s
# Vitest: 2 files, 4 tests passed in 961ms
# TypeScript and Vite production build: passed; 38 modules transformed

make e2e
# Playwright Chromium: 1 passed in 1.5s

make smoke
# API: ok, database: ok
# simulator: ok, database: ok
# web: ok
```

The pytest suite includes PostgreSQL integration tests, tenant-isolation attacks, tool permissions and contracts, simulator transitions/idempotency, policy properties, LangGraph topology, and an authoritative orchestration end-to-end test.

## Defects Found and Fixed

1. The Vite development server rejected the Compose browser hostname `web` with HTTP 403. `web` is now an explicit allowed development host.
2. Scenario launch called `crypto.randomUUID()` unconditionally. That API is unavailable on the non-secure `http://web:5173` origin, so launch failed before reaching the API. The console now uses Web Crypto when present and a local idempotency-only fallback when it is not. A frontend regression test covers this environment.
3. Setup and status documentation still described the operations API and console as planned and did not give one clean-volume reproduction path. The project brief, architecture status, README, and build state now match the implemented system and the destructive clean command is explicitly labeled.

## Screenshots Still Needed

No screenshot is required for the deterministic quality gate. Before a public demo or release artifact is prepared, capture and version:

- the resolved desktop console at a standard viewport;
- a narrow/mobile responsive view;
- loading, empty, and connection-error states;
- a policy-denied or `needs_review` workflow; and
- the approval interaction once that Phase 2 UI exists.

Cross-browser visual baselines and automated accessibility evidence are also still needed for a release-quality UI sign-off.

## Limitations

- Only payment-captured/order-missing has an end-to-end resolution workflow. The other three core scenarios remain planned.
- Authentication uses synthetic local bearer principals; it is not production identity or session management.
- Orchestration runs in the API process without durable graph checkpoint/resume after process loss.
- SSE reconnects by fetching a fresh projection and has no resumable event IDs.
- The scripted model is deterministic; a provider-neutral real-model adapter is not implemented.
- Approval grant/deny operations and approval UI are not implemented.
- The first `make e2e` run downloads a large pinned Playwright image and therefore requires registry access.
- Formal accessibility automation, mobile/cross-browser visual baselines, load testing, and retention policies remain open.

## Phase 2 Entry Criteria

The audited vertical slice is ready to serve as the Phase 2 baseline. Phase 2 work should begin only while the following remain true:

1. `make verify`, `make e2e`, and `make smoke` pass on the target development environment.
2. Migration head remains reproducible from an empty Compose volume.
3. New workflows preserve tenant isolation, typed tools, deterministic policy, mutation idempotency, immutable audit, and independent authoritative verification.
4. New scenarios add authoritative end-to-end assertions rather than agent-claim assertions.
5. Any durable worker/checkpoint, production identity, approval, or model-provider choice receives an explicit architecture decision before implementation.

The exact next task is to implement the duplicate-webhook scenario end to end through the scenario catalog, orchestration, verifier, operations projection, console, and deterministic tests without duplicating its business effect.
