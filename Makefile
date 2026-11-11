COMPOSE := docker compose -f infra/docker-compose.yml
PY_RUN := $(COMPOSE) run --build --rm --no-deps --user $(shell id -u):$(shell id -g) -e RUFF_CACHE_DIR=/tmp/ruff-cache -v $(CURDIR):/workspace migration
WEB_RUN := $(COMPOSE) run --build --rm --no-deps web
WEB_FORMAT := $(COMPOSE) run --build --rm --no-deps -v $(CURDIR)/apps/web:/source web ./node_modules/.bin/prettier

.PHONY: build up down logs ps smoke migrate seed lint format format-check test web-build e2e verify eval-smoke eval-full chaos-report

build:
	$(COMPOSE) build

up:
	$(COMPOSE) up --build -d --wait --wait-timeout 120

down:
	$(COMPOSE) down --remove-orphans

logs:
	$(COMPOSE) logs -f

ps:
	$(COMPOSE) ps

smoke:
	./scripts/smoke.sh

migrate:
	$(COMPOSE) up -d postgres --wait --wait-timeout 60
	$(COMPOSE) run --build --rm migration alembic upgrade head
	$(COMPOSE) run --build --rm migration python -m resolveai_api.orchestration.checkpoints

seed: migrate
	$(COMPOSE) run --build --rm migration python -m resolveai_api.seed

lint:
	$(PY_RUN) ruff check .
	$(WEB_RUN) npm run lint

format:
	$(PY_RUN) ruff check --fix .
	$(PY_RUN) ruff format .
	$(WEB_FORMAT) --write /source

format-check:
	$(PY_RUN) ruff format --check .
	$(WEB_RUN) npm run format

test:
	$(MAKE) migrate
	$(PY_RUN) pytest
	$(WEB_RUN) npm test

web-build:
	$(WEB_RUN) npm run build

e2e: seed up
	$(COMPOSE) run --build --rm e2e

verify: lint format-check test web-build

eval-smoke:
	$(PY_RUN) python -m resolveai_api.evaluation.cli run --smoke --runs 1 --seed 20261111 \
		--json artifacts/evaluation/smoke.json --csv artifacts/evaluation/smoke.csv

eval-full:
	$(PY_RUN) python -m resolveai_api.evaluation.cli run --runs 3 --seed 20261111 \
		--json artifacts/evaluation/full.json --csv artifacts/evaluation/full.csv

chaos-report:
	$(PY_RUN) python -m resolveai_api.chaos.cli --seed 20261111 \
		--json artifacts/chaos/report.json --markdown docs/CHAOS_REPORT.md
