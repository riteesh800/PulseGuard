# PulseGuard Technology Stack

Every production runtime, library, and infrastructure image version is pinned to keep local development, CI, and Kubernetes deployments reproducible.

## Application Runtime & Core Libraries

### Backend (`backend/pyproject.toml`)
| Component | Selected Version | Purpose |
|---|---|---|
| Python | `3.11.9` (image `python:3.11.18-slim-bookworm`) | Backend API, scheduler, and Celery workers |
| FastAPI | `0.165.0` | Versioned REST API & OpenAPI documentation |
| Uvicorn | `0.34.0` | ASGI HTTP server |
| SQLAlchemy | `2.0.36` | Async/sync ORM & parameterized SQL queries |
| Alembic | `1.14.0` | Version-controlled PostgreSQL schema migrations |
| asyncpg | `0.30.0` | High-performance async PostgreSQL driver |
| psycopg2-binary | `2.9.10` | Sync PostgreSQL driver for Alembic and Celery workers |
| Pydantic / pydantic-settings | `2.14.3` / `2.7.0` | Request/response schemas and fail-safe env config |
| httpx | `0.28.1` | Async HTTP probe and webhook client (with `httpcore` IP pinning) |
| Celery / Kombu | `5.7.0` / `5.7.0` | Distributed background job execution and Redis message transport |
| redis-py | `7.4.1` | Redis broker, rate limit, and revocation cache client |
| argon2-cffi | `23.1.0` | Argon2id password hashing |
| PyJWT | `2.15.1` | Short-lived access and refresh JWT issuance/validation |
| cryptography | `50.0.0` | Fernet symmetric encryption for stored webhook/SMTP secrets |
| slowapi | `0.1.9` | Endpoint rate limiting |
| structlog | `24.4.0` | Structured JSON and console logging |
| prometheus-client | `0.21.1` | Prometheus metrics export |
| scikit-learn / NumPy / Joblib | `1.9.1` / `2.4.6` / `1.6.0` | ML telemetry anomaly detection & outage-risk prediction |
| Pytest / Ruff / Mypy / Bandit / pip-audit | `9.2.0` / `0.8.4` / `1.13.0` / `1.8.0` / `2.7.3` | Testing, linting, typing, SAST, and dependency CVE scanning |

### Frontend (`frontend/package.json`)
- **React** `18.3.1`, **React Router DOM** `6.30.6`, **TypeScript** `5.6.3`, **Vite** `6.0.5`, **Lucide React** `0.468.0`
- **Vitest** `2.1.8` + **React Testing Library** `16.1.0` + **jsdom** `25.0.1`
- **ESLint** `9.16.0` + **Prettier** `3.4.2`

### Data & Infrastructure Containers (Pinned Official Images — Phase 3–5)
- **PostgreSQL:** `postgres:16.6-alpine3.20`
- **Redis:** `redis:7.4.1-alpine3.20`
- **Nginx (frontend runtime):** `nginxinc/nginx-unprivileged:1.31.7-alpine3.24-slim`
- **Prometheus:** `prom/prometheus:v3.0.1`
- **Grafana:** `grafana/grafana:11.4.0`
- **Loki:** `grafana/loki:3.3.1`
- **Grafana Alloy:** `grafana/alloy:v1.5.1`
- **Alertmanager:** `prom/alertmanager:v0.27.0`

## DevSecOps, Kubernetes, GitOps & IaC
- **CI/CD:** GitHub Actions with SHA-pinned official actions (`checkout`, `setup-python`, `setup-node`, `build-push-action`, `login-action`, `metadata-action`)
- **Security Scanners:** Gitleaks, Trivy (filesystem + container image), `pip-audit`, `npm audit`, Bandit, Ruff, CycloneDX/Syft SBOM
- **Kubernetes & Packaging:** Helm v3 (`deploy/helm/pulseguard`), targeting `kind` or `minikube` locally
- **GitOps:** Argo CD (`deploy/argocd/`)
- **IaC:** Terraform (`>= 1.6`, `terraform/`) — AWS non-production VPC + single cost-bounded EC2/RDS-optional or Docker-host demo blueprint (explicitly approval-gated)
