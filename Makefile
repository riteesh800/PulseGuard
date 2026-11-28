.PHONY: help dev dev-obs down logs test lint migrate seed clean

help: ## Show available PulseGuard development and operations commands
	@echo "PulseGuard Makefile Commands:"
	@echo "  make dev       - Ensure .env exists and start core PulseGuard stack via Docker Compose"
	@echo "  make dev-obs   - Start core stack plus Prometheus, Grafana, Loki, Alloy, Alertmanager"
	@echo "  make down      - Stop containers while preserving persistent database volumes"
	@echo "  make logs      - Tail logs from core application containers"
	@echo "  make test      - Run backend, demo-target, and frontend test suites locally"
	@echo "  make lint      - Run backend (Ruff, Mypy, Bandit) and frontend (ESLint, build) checks"
	@echo "  make migrate   - Run Alembic database migrations inside the API container"
	@echo "  make seed      - Insert local demo user, demo-target monitor, and console channel"
	@echo "  make clean     - Remove local Python/Node caches (does NOT wipe Docker DB volumes)"

.env:
	cp .env.example .env

dev: .env ## Start core PulseGuard stack (API, frontend, scheduler, worker, Postgres, Redis, demo-target)
	docker compose up --build -d

dev-obs: .env ## Start core stack + full observability stack
	docker compose -f compose.yaml -f compose.observability.yaml up --build -d

down: ## Stop all Compose services (keeps named persistent volumes intact)
	docker compose -f compose.yaml -f compose.observability.yaml down

logs: ## Follow logs of core application services
	docker compose logs -f api scheduler worker demo-target

test: ## Run backend, demo-target, and frontend test suites
	./scripts/test.sh

lint: ## Run static analysis, linting, and typechecks
	cd backend && .venv/bin/ruff check app tests && .venv/bin/mypy app && .venv/bin/bandit -r app -c pyproject.toml
	cd frontend && npm run lint && npm run build

migrate: ## Apply pending Alembic schema migrations in Compose
	docker compose run --rm migrate

seed: ## Explicitly seed demo data into local development database
	docker compose exec api python -m app.seed

clean: ## Remove local build/cache directories (safe: preserves DB volumes and .env)
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache frontend/dist frontend/.eslintcache
