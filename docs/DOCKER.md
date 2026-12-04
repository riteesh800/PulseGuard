# Docker and Docker Compose Guide

## Container Hardening

All application Dockerfiles (`docker/api.Dockerfile`, `docker/worker.Dockerfile`, `docker/frontend.Dockerfile`, `demo-target/Dockerfile`) apply:

1. **Multi-stage builds:** Build virtual environments and production Vite bundles in builder stages; runtime images exclude compilers, Node toolchains, and test packages.
2. **Pinned base images:** `python:3.11.18-slim-bookworm`, `node:22.23.5-alpine3.24`, `nginxinc/nginx-unprivileged:1.31.7-alpine3.24-slim`, `postgres:16.6-alpine3.20`, `redis:7.4.1-alpine3.20`.
3. **Non-root users:** API/worker/scheduler run as UID `10001`, demo-target runs as UID `10002`, and Nginx frontend runs unprivileged as UID `101` on port `8080`.
4. **Read-only filesystems & dropped capabilities:** Services in `compose.yaml` configure `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, and narrow `tmpfs` mounts (`/tmp`, Nginx cache/run).
5. **Controlled startup ordering:** `migrate` runs `alembic upgrade head` once after `postgres` passes `pg_isready`, and `api`/`scheduler`/`worker` wait for `migrate` (`service_completed_successfully`) and `redis` (`service_healthy`).
6. **Network isolation:** `postgres` and `redis` live strictly on `pulseguard_internal` and do not publish host ports by default.

## Commands

### Core Stack
```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
docker compose logs -f api scheduler worker demo-target
```

Windows PowerShell:
```powershell
.\scripts\dev-up.ps1
```

### With Full Observability Profile
```bash
docker compose -f compose.yaml -f compose.observability.yaml up --build -d
```
Windows PowerShell:
```powershell
.\scripts\dev-up.ps1 -WithObservability
```

### Seeding & Teardown
```bash
docker compose exec api python -m app.seed
docker compose -f compose.yaml -f compose.observability.yaml down
```
Note: `down` and `make clean` preserve `postgres_data` and `redis_data` named volumes. To wipe volumes intentionally, run `docker compose down -v`.
