# Model Provider Contract

## Status

The provider-neutral structured-model boundary is **Implemented** and **Verified** for the supervisor, three investigators, and planner. The default provider remains deterministic and requires no external credentials. Policy, approval, execution, tool authorization, and verification remain deterministic application code.

## Providers

- `scripted` is the default. It emits deterministic, schema-validated decisions for local development and the required test suite.
- `openai` calls the OpenAI Responses API over the existing `httpx` dependency. It requests strict JSON-schema output and sets `store: false`.

Both providers implement the same narrow `StructuredModelProvider.generate(...)` protocol and return a validated Pydantic value plus usage metadata. Provider text is never accepted directly into workflow state.

## Trust and Capability Boundary

Model input is serialized structured evidence and is explicitly labelled untrusted. Model output is validated with strict Pydantic schemas that reject unknown fields.

No model request receives tools. Investigator nodes perform fixed read-tool calls in application code before model evaluation. The planner can recommend only the allow-listed action names `create_order` and `send_notification`; deterministic code validates authoritative evidence and compiles exact arguments and idempotency keys. Existing role checks, policy checks, execution, continuous invariants, and independent verification remain authoritative.

Prompts are packaged Markdown files under `apps/api/src/resolveai_api/llm/prompts/`. Identifiers use the immutable `name.vN` form. Each call records the identifier and SHA-256 content hash.

## Configuration

The normal stack uses:

```env
LLM_PROVIDER=scripted
LLM_MODEL=gpt-4.1-mini
```

To opt into OpenAI, set:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=...
LLM_MODEL=gpt-4.1-mini
LLM_TIMEOUT_SECONDS=30
LLM_MAX_ATTEMPTS=3
LLM_RETRY_BASE_SECONDS=0.5
LLM_MAX_RETRY_DELAY_SECONDS=10
LLM_INPUT_COST_PER_MILLION=0
LLM_OUTPUT_COST_PER_MILLION=0
```

The API refuses to start with `LLM_PROVIDER=openai` and no key. A key is never required for scripted operation or normal tests. Cost rates default to zero because provider pricing changes; set them explicitly from the current price sheet to obtain meaningful estimates.

## Reliability and Recording

Each call has a bounded timeout and attempt count. Transport failures and HTTP `408`, `409`, `429`, and selected `5xx` responses use exponential backoff with jitter. `Retry-After` is honored within the configured maximum delay. Quota and billing-limit responses are not retried. Authentication, validation, refusal, malformed output, and ordinary rejected requests fail closed with safe error codes.

Every model-backed `AgentRun` stores only structured inputs/outputs and a `model_call` record containing provider, model, prompt version/hash, response ID, attempts, input/output/total tokens, latency, and estimated cost. API keys, raw hidden reasoning, and unrestricted prompt/response transcripts are not stored.

## Tests

The required suite uses scripted and mocked HTTP providers:

```bash
make test
```

The live smoke test is opt-in and is skipped otherwise:

```bash
RUN_LIVE_MODEL_TESTS=1 OPENAI_API_KEY=... \
  docker compose -f infra/docker-compose.yml run --build --rm \
  -e RUN_LIVE_MODEL_TESTS=1 -e OPENAI_API_KEY migration \
  pytest -m live_model tests/live/test_openai_provider_live.py
```

The live test checks provider/schema compatibility only. It is not proof of business correctness and is not part of the deterministic quality gate.
