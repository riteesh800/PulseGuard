# PulseGuard — Self-Healing Website & API Health Monitor

[![CI Pipeline](https://github.com/riteesh800/PulseGuard/actions/workflows/ci.yaml/badge.svg)](https://github.com/riteesh800/PulseGuard/actions/workflows/ci.yaml)
[![DevSecOps Security](https://github.com/riteesh800/PulseGuard/actions/workflows/security.yaml/badge.svg)](https://github.com/riteesh800/PulseGuard/actions/workflows/security.yaml)
[![Deploy Production](https://github.com/riteesh800/PulseGuard/actions/workflows/deploy.yaml/badge.svg)](https://github.com/riteesh800/PulseGuard/actions/workflows/deploy.yaml)

PulseGuard is a self-hosted, DevOps-focused website and API monitoring platform built as a final-year engineering project. It executes asynchronous SSRF-hardened HTTP/HTTPS probes, persists uptime and latency history in PostgreSQL, scores monitor telemetry with an ML Anomaly & Outage Risk Predictor, opens and resolves multi-failure incidents, sends alerts across Console/Slack/Discord/SMTP channels, and triggers strictly bounded HMAC-SHA256 signed remediation webhooks—backed by a structured `main` / `dev` / `feature/*` Git branching strategy, GitHub Actions CI/CD + ML validation gates, automatic Render live deployment, Docker Compose, Prometheus/Grafana/Loki observability, Helm/Kubernetes, Argo CD GitOps, and optional AWS Terraform IaC.

> **Important Scope Clarification:** PulseGuard does **not** run arbitrary shell commands or restart third-party servers directly. Automated remediation requires an authorized, HMAC-verifying webhook endpoint controlled by the service owner (demonstrated safely using the bundled isolated `demo-target` service).

---

## Repository & Live Deployment Links

- **GitHub Repository:** https://github.com/riteesh800/PulseGuard
- **Live Application URL:** Deployed automatically on merge to `main` via [`.github/workflows/deploy.yaml`](.github/workflows/deploy.yaml) and [`render.yaml`](render.yaml) — see [Render Live Deployment Guide](docs/RENDER_DEPLOY.md) to connect `RENDER_DEPLOY_HOOK_URL` and `LIVE_APP_URL`.

---

## Architecture

```mermaid
flowchart TD
    U[User / Browser] --> FE[React + Vite Dashboard]
    FE -->|/api/v1| API[FastAPI REST API]
    API --> DB[(PostgreSQL)]
    API --> REDIS[(Redis)]
    API --> ML[ML Anomaly & Outage Risk Predictor]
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

## Git Branching & CI/CD Pipeline

- **Structured Branching Strategy:** `feature/*` -> Pull Request -> `dev` -> Pull Request -> `main` (enforced by CI `branch-policy-check` and documented in [docs/CI_CD.md](docs/CI_CD.md)).
- **Every Pull Request:** Runs `ruff`, `mypy`, `alembic upgrade head`, backend + PostgreSQL + Redis `pytest`, **ML Model Validation Gate** (`python -m app.ml.validation` + `pytest tests/test_ml_model_validation.py`), `demo-target` tests, ESLint, Vitest, Vite production build, multi-Dockerfile builds, Gitleaks secret detection, Bandit SAST, `pip-audit`, `npm audit`, and Trivy filesystem/image scans.
- **Merging to `main`:** Automatically triggers live deployment to Render (`.github/workflows/deploy.yaml` + `render.yaml`) and publishes immutable SHA-tagged container images + CycloneDX SBOMs to GHCR (`.github/workflows/release.yaml`).

---

## Technology Stack

- **Frontend:** React 18.3, TypeScript 5.6, Vite 6.0, React Router 6.30, Vitest, ESLint, Prettier
- **Backend API & Workers:** Python 3.11, FastAPI 0.165, SQLAlchemy 2.0, Alembic 1.14, Celery 5.4, Redis 5.2, httpx 0.28 (`httpcore` IP pinning), Argon2id, PyJWT 2.15, Fernet encryption, structlog
- **ML Anomaly & Risk Model:** scikit-learn 1.9 (`StandardScaler` + `RandomForestClassifier`), NumPy 2.4, Joblib 1.6, automated held-out F1/ROC-AUC/slice/SLA validation gates
- **Data & Messaging:** PostgreSQL 16.6, Redis 7.4
- **Demo Target:** Isolated FastAPI service (`demo-target/`) with simulated outage/degraded modes and HMAC verification
- **Observability:** Prometheus v3.0, Alertmanager v0.27, Loki 3.3, Grafana Alloy v1.5, Grafana 11.4
- **Delivery & Infra:** Docker & Compose, Render (`render.yaml`), GitHub Actions (SHA-pinned), Gitleaks, Trivy, Bandit, `pip-audit`, `npm audit`, Helm v3, Kubernetes (`kind`/`minikube`), Argo CD, Terraform (`>= 1.6`)

See [docs/TECH_STACK.md](docs/TECH_STACK.md) for exact pinned versions.

---

## Prerequisites

- **Core local development & unit/API/ML tests:** Python 3.11+, Node.js 22+, npm 10+
- **Containerized full stack & observability:** Docker Engine + Docker Compose v2
- **Live Cloud Deployment:** Render account connected via [`render.yaml`](render.yaml) (free tier supported)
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

### 3. Migrations, Seed, ML Validation, Logs & Stop
```bash
make migrate   # Run Alembic upgrade head
make seed      # Explicitly create demo user (demo@pulseguard.local), monitor & channel
make logs      # Tail container logs
make down      # Stop containers (preserves persistent DB/Redis volumes)
make test      # Run backend, ML validation gate, demo-target, and frontend test suites locally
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

## Documentation Index

- [Architecture Overview](docs/ARCHITECTURE.md) & [ADRs](docs/decisions/)
- [Database Design](docs/DATABASE.md) & [Backup / Recovery](docs/BACKUP_AND_RECOVERY.md)
- [API Reference](docs/API.md)
- [Security Threat Model](docs/SECURITY_THREAT_MODEL.md) & [DevSecOps](docs/DEVSECOPS.md)
- [Local Development](docs/LOCAL_DEVELOPMENT.md) & [Docker Guide](docs/DOCKER.md)
- [CI/CD Pipelines & Branching](docs/CI_CD.md) & [Render Live Deployment](docs/RENDER_DEPLOY.md)
- [Observability Guide](docs/OBSERVABILITY.md)
- [Kubernetes & Helm](docs/KUBERNETES.md) & [Argo CD GitOps](docs/GITOPS_ARGOCD.md)
- [Terraform Cloud Option](docs/TERRAFORM.md)
- [Operational Runbooks](docs/RUNBOOKS.md)
- [Demo Script](docs/DEMO_GUIDE.md)
- [Final-Year Project Report Notes](docs/PROJECT_REPORT_NOTES.md)
- [Build Progress Log](docs/BUILD_PROGRESS.md)
