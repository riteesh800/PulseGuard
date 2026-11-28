# PulseGuard Architecture

## System Overview

PulseGuard is a self-hosted, service-oriented website and API health monitoring platform with automated incident detection, multi-channel notifications, and controlled HMAC-signed webhook remediation.

The application is split into clean operational processes that share configuration semantics across local Docker Compose and Kubernetes:

1. **Frontend (`frontend`)**: React + TypeScript + Vite SPA served via Nginx in containerized deployments. Communicates with `/api/v1` using `HttpOnly` cookie sessions.
2. **API (`api`)**: FastAPI REST service handling authentication, user isolation, monitor CRUD, paginated history, incident queries, notification channel management, remediation configuration, audit logs, `/health/live`, `/health/ready`, and `/metrics`.
3. **Scheduler (`scheduler`)**: Stateless background loop (`app.workers.scheduler`) polling PostgreSQL with `FOR UPDATE SKIP LOCKED` to dispatch due monitor checks to Redis/Celery without duplicate runs, plus periodic check/token retention cleanup.
4. **Worker (`worker`)**: Celery worker pool executing SSRF-hardened asynchronous HTTP probes, updating monitor state, managing incident state machines, queuing notifications, and executing bounded HMAC-signed remediation webhooks. Exposes worker Prometheus metrics on port `9101`.
5. **PostgreSQL (`postgres`)**: Primary relational store managed via SQLAlchemy 2.0 and Alembic migrations.
6. **Redis (`redis`)**: Celery broker, result backend, and distributed cooldown/rate-limit coordination store.
7. **Demo Target (`demo-target`)**: Isolated FastAPI target service with switchable `/health` states (`healthy`, `degraded`, `down`) and an HMAC-verifying `/remediate` endpoint for safe local demonstrations.
8. **Observability Stack (`prometheus`, `grafana`, `loki`, `alloy`, `alertmanager`)**: Optional Compose profile (`compose.observability.yaml`) collecting metrics, structured JSON logs, provisioned dashboards, and infrastructure alerts.

## Architecture Diagram

```mermaid
flowchart TD
    User[User / Browser] -->|HTTPS / HTTP| FE[React + Vite Dashboard]
    FE -->|/api/v1| API[FastAPI API Service]
    API -->|SQLAlchemy Async| DB[(PostgreSQL)]
    API -->|Rate Limit / Revocation| REDIS[(Redis)]

    SCHED[Stateless Scheduler] -->|SELECT FOR UPDATE SKIP LOCKED| DB
    SCHED -->|Enqueue Check Task| REDIS
    SCHED -->|Metrics :9102| PROM[Prometheus]

    REDIS -->|Celery Tasks| WORKER[Celery Worker Pool]
    WORKER -->|SSRF-Pinned HTTP Probe| TARGET[Monitored Target / Demo Target]
    WORKER -->|Persist Checks & Incidents| DB
    WORKER -->|Async Dispatch| NOTIFY[Notification Providers: Console / Slack / Discord / SMTP]
    WORKER -->|HMAC-SHA256 Signed POST| REM[Allowlisted Remediation Webhook]
    WORKER -->|Metrics :9101| PROM

    API -->|Metrics /metrics| PROM
    PROM --> GRAF[Grafana Dashboards]
    PROM --> AM[Alertmanager]

    API -->|Structured JSON Logs| ALLOY[Grafana Alloy]
    WORKER -->|Structured JSON Logs| ALLOY
    SCHED -->|Structured JSON Logs| ALLOY
    ALLOY --> LOKI[Loki]
    LOKI --> GRAF
```

## Incident & Self-Healing Lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: Monitor created
    pending --> up: Check passes & latency <= threshold
    pending --> degraded: Check passes & latency > threshold
    pending --> down: Consecutive failures >= failure_threshold (opens incident)

    up --> degraded: Check passes & latency > threshold
    up --> down: Consecutive failures >= failure_threshold (opens incident)
    degraded --> up: Check passes & latency <= threshold
    degraded --> down: Consecutive failures >= failure_threshold (opens incident)

    down --> up: Consecutive successes >= recovery_threshold (resolves incident)
    down --> degraded: Consecutive successes >= recovery_threshold & slow (resolves incident)

    up --> paused: User pauses monitor
    degraded --> paused: User pauses monitor
    down --> paused: User pauses monitor
    pending --> paused: User pauses monitor
    paused --> pending: User resumes monitor
```

## Key Operational Boundaries

- **Migrations:** Executed as a controlled one-shot step (`alembic upgrade head`) rather than concurrently on every API replica startup.
- **Health Probes:**
  - `/health/live`: Checks only process responsiveness (never restarts healthy API pods just because a downstream dependency blips).
  - `/health/ready`: Verifies PostgreSQL connectivity and Redis availability before accepting traffic.
- **Remediation Safety:** Disabled by default; requires explicit UI confirmation; signs payloads with HMAC-SHA256 + timestamp + unique `event_id`; enforces cooldowns and hourly action budgets; never runs shell commands or container socket calls.
