# ResolveAI Evaluation Runner

## Purpose and trust boundary

The evaluation runner compares four capability-based subjects over the versioned scenario catalog:

1. `rules_only`
2. `single_agent`
3. `multi_agent`
4. `multi_agent_with_verifier`

Each subject receives only scenario input, family, difficulty, seeded active faults, and approval need. It does not receive expected final state, required/forbidden actions, invariant definitions, or evaluation limits. The packaged subjects are deterministic reference implementations used to exercise the harness without credentials. The system interface is pluggable so authoritative workflow adapters can replace them as more scenarios gain domain implementations.

The current catalog has one authoritative simulator scenario and 21 declarative contracts. Therefore the runner labels its grading mode `deterministic_contract_state`: a contract environment converges to expected state only when required actions are complete, forbidden actions are absent, and all active seeded faults are recovered. This is reproducible evaluation infrastructure, not a claim that all 22 scenarios execute against authoritative business tables. Authoritative end-to-end promotion remains tracked in `BUILD_STATE.md`.

## Deterministic grading

For every scenario/system/run tuple, the runner derives a stable signed-63-bit seed from the base seed, scenario ID, run index, and system name. The simulator fault planner uses that seed, and the report records its SHA-256 fingerprint.

Deterministic software grades:

- resolution success;
- exact final-state correctness;
- root-cause family correctness;
- required-action completeness and forbidden-action avoidance;
- invariant violations;
- whether human escalation matched approval/review requirements;
- recovery of every active fault;
- tool-call, latency, and cost limits; and
- tool calls, wall-clock latency, input/output tokens, and estimated cost.

Resolution success requires every deterministic correctness and limit check to pass. A model-generated explanation or judge score cannot change it.

The optional OpenAI judge scores only explanation clarity, relevance, and concision from 1–5 using `evaluation_judge.v1`. Its structured result, prompt version, token usage, and estimated cost are recorded separately. Retrieved/scenario text is explicitly untrusted. Normal tests and benchmarks use no judge and require no API key.

## Commands

Run the three-scenario CI smoke matrix once per subject:

```bash
make eval-smoke
```

Run all 22 definitions three times per subject (264 evaluations):

```bash
make eval-full
```

Customize the dataset, run count, and seed:

```bash
docker compose -f infra/docker-compose.yml run --build --rm --no-deps \
  --user "$(id -u):$(id -g)" -v "$PWD:/workspace" migration \
  python -m resolveai_api.evaluation.cli run \
  --difficulty hard --runs 5 --seed 41021 \
  --json artifacts/evaluation/hard.json \
  --csv artifacts/evaluation/hard.csv
```

Enable the subjective judge only with explicit OpenAI configuration:

```bash
docker compose -f infra/docker-compose.yml run --build --rm --no-deps \
  -e LLM_PROVIDER=openai -e OPENAI_API_KEY=... \
  -e LLM_INPUT_COST_PER_MILLION=... -e LLM_OUTPUT_COST_PER_MILLION=... \
  --user "$(id -u):$(id -g)" -v "$PWD:/workspace" migration \
  python -m resolveai_api.evaluation.cli run --smoke --judge openai
```

## Output and regression comparison

JSON contains report metadata, dataset fingerprint, every raw result, and per-system aggregates. CSV contains one flat row per scenario/system/run. Writes are atomic, and generated files under `artifacts/evaluation/` are ignored by Git.

Compare reports from the same dataset definition:

```bash
docker compose -f infra/docker-compose.yml run --rm --no-deps \
  --user "$(id -u):$(id -g)" -v "$PWD:/workspace" migration \
  python -m resolveai_api.evaluation.cli compare \
  artifacts/evaluation/baseline.json artifacts/evaluation/candidate.json
```

Or compare while running:

```bash
docker compose -f infra/docker-compose.yml run --rm --no-deps \
  --user "$(id -u):$(id -g)" -v "$PWD:/workspace" migration \
  python -m resolveai_api.evaluation.cli run --runs 3 \
  --compare artifacts/evaluation/baseline.json --regression-threshold 0.01
```

Comparison fails with exit code 1 when dataset fingerprints, scenario ordering, system sets, base seeds, or repetition counts differ, or when any deterministic quality rate drops by more than the threshold. Latency, token, and cost values remain visible but are not default regression gates because host performance and provider pricing can change independently of correctness.
