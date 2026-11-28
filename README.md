# PulseGuard — Self-Healing Website & API Health Monitor

[![CI Pipeline](https://github.com/your-org/pulseguard/actions/workflows/ci.yaml/badge.svg)](.github/workflows/ci.yaml)
[![DevSecOps Security](https://github.com/your-org/pulseguard/actions/workflows/security.yaml/badge.svg)](.github/workflows/security.yaml)

PulseGuard is a self-hosted, DevOps-focused website and API monitoring platform built as a final-year engineering project. It executes asynchronous SSRF-hardened HTTP/HTTPS probes, persists uptime and latency history in PostgreSQL, opens and resolves multi-failure incidents, sends alerts across Console/Slack/Discord/SMTP channels, and triggers strictly bounded HMAC-SHA256 signed remediation webhooks—backed by Docker Compose, GitHub Actions DevSecOps pipelines, Prometheus/Grafana/Loki observability, Helm/Kubernetes, Argo CD GitOps, and optional AWS Terraform IaC.

> **Important Scope Clarification:** PulseGuard does **not** run arbitrary shell commands or restart third-party servers directly. Automated remediation requires an authorized, HMAC-verifying webhook endpoint controlled by the service owner (demonstrated safely using the bundled isolated `demo-target` service).

---

## Architecture

```mermaid
flowchart TD
    U[User / Browser] --> FE[React + Vite Dashboard]
    FE -->|/api/v1| API[FastAPI REST API]
    API --> DB[(PostgreSQL)]
    API --> REDIS[(Redis)]
    SCHED[Stateless Scheduler] -->|FOR UPDATE SKIP LOCKED| DB
    SCHED -->|Enqueue Jobs| REDIS
    SCHED -->|Metrics :9102| PROM[Prometheus]
    REDIS -->|Celery Queues| W[Celery Worker Pool]
    W -->|SSRF-Pinned HTTP Probe| TARGET[Target / Demo Target]
    W --> DB
    W --> NOTIFY[Notifications: Console / Slack / Discord / SMTP]
    W --> REM[HMAC-Signed Remediation Webhook]
    W -->|Metrics :9101| PROM
    API -->|Metrics /metrics| PROM
    PROM --> GRAF[Grafana]
    PROM --> AM[Alertmanager]
    API --> ALLOY[Grafana Alloy]
    W --> ALLOY
    SCHED --> ALLOY
    ALLOY --> LOKI[Loki]
    LOKI --> GRAF
```

---

## Technology Stack

- **Frontend:** React 18.3, TypeScript 5.6, Vite 6.0, React Router 6.30, Vitest, ESLint, Prettier
- **Backend API & Workers:** Python 3.11, FastAPI 0.165, SQLAlchemy 2.0, Alembic 1.14, Celery 5.4, Redis 5.2, httpx 0.28 (`httpcore` IP pinning), Argon2id, PyJWT 2.15, Fernet encryption, structlog
- **Data & Messaging:** PostgreSQL 16.6, Redis 7.4
- **Demo Target:** Isolated FastAPI service (`demo-target/`) with simulated outage/degraded modes and HMAC verification
- **Observability:** Prometheus v3.0, Alertmanager v0.27, Loki 3.3, Grafana Alloy v1.5, Grafana 11.4
- **Delivery & Infra:** Docker & Compose, GitHub Actions (SHA-pinned), Gitleaks, Trivy, Bandit, `pip-audit`, `npm audit`, Helm v3, Kubernetes (`kind`/`minikube`), Argo CD, Terraform (`>= 1.6`)

See [docs/TECH_STACK.md](docs/TECH_STACK.md) for exact pinned versions.

---

## Prerequisites

- **Core local development & unit/API tests:** Python 3.11+, Node.js 22+, npm 10+
- **Containerized full stack & observability:** Docker Engine + Docker Compose v2
- **Optional Kubernetes & GitOps:** `kubectl`, `helm`, `kind` or `minikube`, Argo CD
- **Optional Cloud IaC:** `terraform >= 1.6` and AWS credentials

---

## Local Setup & Commands

### 1. Environment Setup
```bash
cp .env.example .env
# Optional: replace placeholder dev secrets with fresh random secrets
./scripts/generate-dev-secrets.sh
```
On Windows PowerShell:
```powershell
Copy-Item .env.example .env
```

### 2. Start with Docker Compose
Core stack (Frontend, API, Migrate, Scheduler, Worker, PostgreSQL, Redis, Demo Target):
```bash
docker compose up --build -d
```
Core stack + Observability (Prometheus, Alertmanager, Loki, Alloy, Grafana):
```bash
docker compose -f compose.yaml -f compose.observability.yaml up --build -d
```
Windows PowerShell:
```powershell
.\scripts\dev-up.ps1
.\scripts\dev-up.ps1 -WithObservability
```

### 3. Migrations, Seed, Logs & Stop
```bash
make migrate   # Run Alembic upgrade head
make seed      # Explicitly create demo user (demo@pulseguard.local), monitor & channel
make logs      # Tail container logs
make down      # Stop containers (preserves persistent DB/Redis volumes)
make test      # Run backend, demo-target, and frontend test suites locally
make lint      # Run Ruff, Mypy, Bandit, ESLint, and Vite TypeScript build
make clean     # Clear local build/test caches (does NOT delete DB volumes)
```

### 4. Default Local URLs & Ports
- **PulseGuard Dashboard:** `http://localhost:3000` (Docker Nginx) or `http://localhost:5173` (Vite dev server)
- **FastAPI REST API & OpenAPI Docs:** `http://localhost:8000/docs`
- **Demo Target Control UI:** `http://localhost:8090`
- **Grafana Dashboards:** `http://localhost:3001` (observability profile)
- **Prometheus:** `http://localhost:9090` (observability profile)
- **Alertmanager:** `http://localhost:9093` (observability profile)
- **Loki:** `http://localhost:3100` (observability profile)

---

## Demo Workflow
Follow [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) for a step-by-step walkthrough of normal monitoring, controlled outage & recovery, Console/Slack/Discord/SMTP alerting, HMAC-signed self-healing against `demo-target`, and observability queries.

---

## Validation Status in Current Environment
- **Verified locally:** Backend unit/API/SSRF/E2E tests (`54 passed`), `demo-target` tests (`1 passed`), Alembic migration `upgrade`/`downgrade`/`upgrade`, Ruff, Mypy, Bandit (`0` issues), `pip-audit` (`0` vulnerabilities), Frontend ESLint (`0` errors/warnings), Vitest (`5 passed`), `tsc -b && vite build`, `npm audit --omit=dev` (`0` high/critical runtime issues).
- **Not executed locally (CLIs/daemons absent on workstation):** Docker Compose container builds/startup, PostgreSQL/Redis live integration containers, remote GitHub Actions runs, `kind`/`minikube` Helm & Argo CD deployments, live Grafana/Loki scraping, and `terraform fmt/validate/plan` (apply is approval-gated). Exact verification commands are documented in each guide.

---

## Documentation Index

- [Architecture Overview](docs/ARCHITECTURE.md) & [ADRs](docs/decisions/)
- [Database Design](docs/DATABASE.md) & [Backup / Recovery](docs/BACKUP_AND_RECOVERY.md)
- [API Reference](docs/API.md)
- [Security Threat Model](docs/SECURITY_THREAT_MODEL.md) & [DevSecOps](docs/DEVSECOPS.md)
- [Local Development](docs/LOCAL_DEVELOPMENT.md) & [Docker Guide](docs/DOCKER.md)
- [CI/CD Pipelines](docs/CI_CD.md)
- [Observability Guide](docs/OBSERVABILITY.md)
- [Kubernetes & Helm](docs/KUBERNETES.md) & [Argo CD GitOps](docs/GITOPS_ARGOCD.md)
- [Terraform Cloud Option](docs/TERRAFORM.md)
- [Operational Runbooks](docs/RUNBOOKS.md)
- [Demo Script](docs/DEMO_GUIDE.md)
- [Final-Year Project Report Notes](docs/PROJECT_REPORT_NOTES.md)
- [Build Progress Log](docs/BUILD_PROGRESS.md)
