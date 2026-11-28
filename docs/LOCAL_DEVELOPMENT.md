# Local Development Guide

## Prerequisites

- **Option A (Full stack via Docker Compose):** Docker Engine + Docker Compose v2
- **Option B (Local runtimes without Docker):** Python 3.11+, Node.js 22+, npm 10+, plus PostgreSQL 16 and Redis 7 (if running full worker queues locally without test fakes)

## Environment Setup

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
   On Windows PowerShell:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Generate unique local secrets (recommended):
   ```bash
   ./scripts/generate-dev-secrets.sh
   ```

## Running Tests Locally Without Docker

The backend test suite supports local execution using SQLite (`aiosqlite`) and `fakeredis` for fast unit/API/security validation when Docker, PostgreSQL, or Redis are unavailable locally:

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
```

Frontend checks:

```bash
cd frontend
npm ci
npm run lint
npm test
npm run build
```

## Configuration Safety Check

You can validate that production configuration safeguards fail safely when placeholder secrets are left active:

```bash
APP_ENV=production python -c "from app.core.config import Settings; Settings()"
```

In production mode, startup fails immediately unless real `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `METRICS_AUTH_TOKEN`, `COOKIE_SECURE=true`, explicit `CORS_ORIGINS`, and empty `SSRF_ALLOWED_INTERNAL_HOSTS` are provided.
