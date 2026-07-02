# GarminDash — developer task runner.
#
# Backend tasks run under uv from apps/api. The unit suite is dependency-light
# and runs on Python 3.11+; heavy/py3.12-only deps stay import-guarded.
# Full deployment walkthrough: docs/DEPLOYMENT.md.

.DEFAULT_GOAL := help
API_DIR := apps/api
WEB_DIR := apps/web
COMPOSE := docker compose

# uv extras needed to import+test the FastAPI app layer.
UV_TEST := uv run --no-project --with pytest --with hypothesis \
	--with fastapi --with httpx --with pydantic --with pydantic-settings \
	--with sqlalchemy --with structlog

.PHONY: help
help: ## Show this help.
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

.PHONY: dev
dev: ## Run the API locally with autoreload (mock data, no DB required).
	cd $(API_DIR) && ENVIRONMENT=dev PYTHONPATH=. \
		uv run --no-project --with fastapi --with "uvicorn[standard]" \
		--with pydantic --with pydantic-settings --with structlog --with sqlalchemy \
		uvicorn garmindash.app:app --reload --host 127.0.0.1 --port 8000

.PHONY: dev-web
dev-web: ## Run the Next.js dashboard locally (mock API mode by default).
	cd $(WEB_DIR) && pnpm install && pnpm dev

.PHONY: up
up: ## Start the core Docker stack (detached; no grafana/backup/workers).
	$(COMPOSE) up -d

.PHONY: up-grafana
up-grafana: ## Start the stack + Grafana profile.
	$(COMPOSE) --profile grafana up -d

.PHONY: down
down: ## Stop and remove the Docker stack.
	$(COMPOSE) down

.PHONY: logs
logs: ## Tail logs from all services.
	$(COMPOSE) logs -f --tail=100

.PHONY: backup
backup: ## Run a daily restic backup via the backup sidecar (profile: backup).
	$(COMPOSE) --profile backup run --rm backup /scripts/backup.sh daily

.PHONY: restore-drill
restore-drill: ## Restore the latest snapshot into a scratch DB (verification).
	$(COMPOSE) --profile backup run --rm backup /scripts/restore.sh

.PHONY: test
test: ## Run the full backend test suite.
	cd $(API_DIR) && PYTHONPATH=. $(UV_TEST) python -m pytest tests -q

.PHONY: test-unit
test-unit: ## Run only the unit test suite (no I/O).
	cd $(API_DIR) && PYTHONPATH=. $(UV_TEST) python -m pytest tests/unit -q

.PHONY: lint
lint: ## Ruff lint + format check.
	cd $(API_DIR) && uv run --no-project --with ruff ruff check .
	cd $(API_DIR) && uv run --no-project --with ruff ruff format --check .

.PHONY: mypy
mypy: ## Mypy strict on the garmindash package (matches CI; needs all extras).
	cd $(API_DIR) && uv run --python 3.12 --all-extras mypy --strict garmindash

.PHONY: fmt
fmt: ## Auto-format + fix imports with ruff.
	cd $(API_DIR) && uv run --no-project --with ruff ruff format .
	cd $(API_DIR) && uv run --no-project --with ruff ruff check --fix .

.PHONY: migrate
migrate: ## Apply Alembic migrations to head (needs DATABASE_URL).
	cd $(API_DIR) && uv run --extra api alembic upgrade head
