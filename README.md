# ResolveAI

ResolveAI is a production-style simulation of safe, auditable business-incident resolution for an e-commerce company. The repository contains the runnable stack, multi-tenant control-plane persistence, deterministic authenticated simulator/scenario APIs, typed role-constrained agent tools, deterministic policy/invariant enforcement, a provider-neutral LangGraph workflow, and a live operations console for payment-captured/order-missing incidents. The default scripted provider is credential-free; an opt-in OpenAI provider drives the supervisor, investigators, and planner while deterministic code retains authority over policy, execution, and verification.

## Repository layout

```text
apps/api/        FastAPI resolution control plane
apps/simulator/  FastAPI simulated business systems
apps/web/        React, TypeScript, and Vite operator UI
packages/common/ Shared Python configuration, logging, and health support
infra/           Docker Compose local environment
tests/           Python scaffold tests
migrations/      Alembic schema migrations
docs/            Product, architecture, decisions, test strategy, and build state
```

## Prerequisites

- Docker with Compose
- Make
- `curl` for the smoke check

Host Python and Node installations are not required for the canonical workflow. Python commands run in the Python 3.12 service image and frontend commands run in the Node image.

## Start locally

Defaults are safe for local development. To customize them, copy `.env.example` to `.env` and keep `.env` uncommitted.

Apply the schema, load deterministic synthetic data for two tenants, and start the complete stack with:

```bash
make seed
make up
make ps
make smoke
```

Open the operations console at <http://localhost:5173>. Use the scenario seed field and **Launch scenario** to start payment-captured/order-missing recovery. The local console uses the seeded Alpha approver identity: review the immutable plan and risk reasons in the approval inbox, then approve it to resume execution from its checkpoint. Reject and request-changes stop the current workflow without running its actions. The console follows the incident over authenticated server-sent events and displays the final authoritative state after independent verification. Choose **Benchmarks** for evaluation-driven system comparisons, filters, metric definitions, and structured scenario trace replay. API documentation is available at <http://localhost:8000/docs> and simulator documentation at <http://localhost:8001/docs>.

Workflow state is checkpointed in PostgreSQL after each LangGraph superstep. The incident workspace displays recovery status and offers pause, resume, and cancel controls. `make migrate` applies both Alembic migrations and package-managed LangGraph checkpoint tables, RLS policies, and runtime grants.

### Reproduce from a clean environment

The following removes only ResolveAI's Compose-managed containers, network, and PostgreSQL volume. Existing local demo data cannot be recovered afterward.

```bash
docker compose -f infra/docker-compose.yml down --volumes --remove-orphans
make up
make seed
make smoke
```

Then open <http://localhost:5173>, keep seed `7319`, choose **Launch scenario**, review the pending plan, and choose **Approve plan**. No mutation occurs while approval is pending. A successful resumed run ends at `resolved` and displays one captured payment, one active order, one sent notification, five passing verification checks, and zero invariant violations. The fifth check proves no invariant was violated during execution, even if a later state could appear repaired.

Run all deterministic checks, then reseed and run the browser flow:

```bash
make verify
make e2e
```

The integration suite deliberately clears fixture tables. `make e2e` runs migrations and seed data before starting its browser test, so no manual repair step is required. Its first run downloads the pinned Playwright browser image and requires container-registry access; subsequent runs use the local image cache.

The simulator's authenticated business/scenario contracts are documented in [`docs/SIMULATOR_API.md`](docs/SIMULATOR_API.md), with the 22-case evaluation matrix in [`docs/SCENARIO_CATALOG.md`](docs/SCENARIO_CATALOG.md), reproducible benchmark commands in [`docs/EVALUATION.md`](docs/EVALUATION.md), and runtime/dashboard telemetry in [`docs/OBSERVABILITY.md`](docs/OBSERVABILITY.md). Agent capability, retry, idempotency, and audit contracts are documented in [`docs/AGENT_TOOLS.md`](docs/AGENT_TOOLS.md), model configuration in [`docs/LLM_PROVIDER.md`](docs/LLM_PROVIDER.md), grounded knowledge ingestion/search in [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md), policy rules in [`docs/POLICY_ENGINE.md`](docs/POLICY_ENGINE.md), and the graph runtime in [`docs/ORCHESTRATION.md`](docs/ORCHESTRATION.md). Local-only tenant-bound credentials are listed in `.env.example`.

Stop the stack with:

```bash
make down
```

## Quality commands

```bash
make lint          # Python Ruff lint plus ESLint
make format-check  # Python Ruff and Prettier formatting checks
make test          # Python pytest plus frontend Vitest
make web-build     # TypeScript and Vite production build
make e2e           # seed/start stack and run the Playwright browser scenario
make verify        # all checks above
make eval-smoke    # deterministic three-scenario/four-system CI benchmark
make eval-full     # all 22 scenarios, three seeded runs, JSON and CSV output
make chaos-report  # execute 13 recovery/safety cases and regenerate the chaos report
```

See `docs/BUILD_STATE.md` for verified commands, known issues, and the exact next task.

## Configuration

Both Python services validate required configuration at startup. `DATABASE_URL` must use the `postgresql+asyncpg://` scheme. Docker Compose derives it from the PostgreSQL variables in `.env.example`; `SIMULATOR_TENANT_TOKENS` maps trusted API tenant context to simulator credentials, and `DEMO_API_TOKENS` maps synthetic local console credentials to fixed tenant/actor identities and roles. `HIGH_VALUE_REFUND_THRESHOLD`, `PLAN_APPROVAL_CONFIDENCE_THRESHOLD`, and `APPROVAL_EXPIRY_SECONDS` configure deterministic approval gates. Logs are emitted as one JSON object per line and include service, environment, level, event, and request correlation fields.

`LLM_PROVIDER=scripted` is the safe default and requires no API key. To use OpenAI, set `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `LLM_MODEL`, and current input/output price rates in `.env`, then rebuild the API. Model calls use bounded retries and strict Pydantic outputs; no mutation tools are sent to investigator agents. Set the optional `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` and `OTEL_TRACE_SAMPLE_RATIO` to export OpenTelemetry-compatible traces; no collector is required for normal local development. See `docs/LLM_PROVIDER.md` for model settings and `docs/OBSERVABILITY.md` for telemetry.

Runtime data access uses the restricted `resolveai_app` PostgreSQL role. The PostgreSQL Compose image includes pgvector for hybrid knowledge retrieval; `make seed` loads all five knowledge categories for both synthetic tenants. Migration and seed commands use the database-owner connection separately. The operations routes use local-only synthetic bearer tokens and are not a production identity design.
