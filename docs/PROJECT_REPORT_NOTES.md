# PulseGuard — Final-Year Engineering Project Report Notes

> **Accuracy Policy:** Only verified architecture, implemented code, and directly executed local test/audit results are stated as facts below. Fields requiring live Docker, Kubernetes, or AWS runtime experiments are explicitly marked `[TO BE MEASURED ON LIVE CLUSTER]`.

---

## 1. Abstract
PulseGuard is a self-hosted website and API health monitoring platform designed around modern DevOps and DevSecOps engineering practices. Built as a service-oriented system (React + TypeScript dashboard, FastAPI REST API, stateless PostgreSQL-backed scheduler, Celery + Redis worker pool, PostgreSQL relational store, and an isolated demo target), PulseGuard schedules asynchronous HTTP/HTTPS probes, detects multi-failure outage incidents and recoveries, dispatches encrypted-credential notifications (Console, Slack, Discord, SMTP), and executes strictly bounded, HMAC-SHA256 signed webhook remediation actions. Around the workload, the project implements a complete software delivery and operations lifecycle: SSRF protection via `httpcore` IP pinning, multi-stage non-root Docker images, GitHub Actions CI/CD with SHA-pinned actions and vulnerability scanning, Prometheus/Grafana/Loki/Alloy observability, Helm + Kubernetes autoscaling and network policies, Argo CD GitOps manifests, and approval-gated Terraform infrastructure.

## 2. Problem Statement
Small development teams and independent engineers often discover website downtime, elevated API latency, or broken endpoints only after end users complain. Commercial SaaS monitoring solutions can be costly or raise data-privacy concerns, while ad-hoc cron scripts lack user isolation, structured incident state tracking, SSRF security against malicious URLs, safe remediation controls, and self-observability.

## 3. Objectives
1. Deliver a multi-user, isolated HTTP/HTTPS monitoring platform with real database-backed uptime, latency, and incident tracking.
2. Eliminate SSRF and DNS rebinding risks when fetching user-supplied target and webhook URLs.
3. Implement safe, non-arbitrary self-healing through explicitly confirmed, HMAC-signed, cooldown- and budget-limited webhooks.
4. Build and document an end-to-end DevOps lifecycle covering containerization, CI/CD, DevSecOps scanning, observability, Kubernetes orchestration, GitOps reconciliation, and cost-guarded IaC.

## 4. Scope
- **Included:** Multi-user auth (`HttpOnly` JWT cookies + Argon2id + token revocation), monitor CRUD & check history, incident state machine, Console/Slack/Discord/SMTP alerts, HMAC-signed remediation, isolated `demo-target`, SSRF IP pinning, Docker Compose, GitHub Actions CI/Security/Release, Prometheus/Alertmanager/Loki/Alloy/Grafana, Helm chart + Argo CD, optional AWS Terraform blueprint.
- **Excluded by design:** Executing arbitrary shell commands on monitored servers, granting cluster-admin Kubernetes privileges for pod restarts, or exposing unauthenticated container control APIs.

## 5. Limitations of Existing Naive Approaches
- Simple cron/curl checks suffer from overlapping runs, lack idempotency, open duplicate alerts on transient network blips, and expose internal/cloud-metadata services (`169.254.169.254`) to SSRF.
- Naively storing secrets in plaintext config or unmasked API responses leaks webhook tokens and SMTP passwords.
- Mixing API request handling and blocking probe loops inside a single process degrades API responsiveness and prevents independent horizontal scaling of workers.

## 6. Proposed Solution & Module Architecture
- **`frontend/` (React + TypeScript + Vite):** Responsive 8-screen dashboard using cookie authentication, browser-local timezone formatting, SVG response-time visualization, and explicit remediation confirmation dialogs.
- **`backend/app/api/` (FastAPI):** Versioned `/api/v1` endpoints, strict per-user ownership queries, request size limits, security headers, rate limiting (`slowapi`), `/health/live`, `/health/ready`, and token-protected `/metrics`.
- **`backend/app/monitoring/` (`ssrf.py`, `probe.py`):** Syntactic URL validation, DNS resolution check, IPv4-mapped IPv6 unwrapping, `SSRFProtectedNetworkBackend` IP pinning on `connect_tcp`, redirect re-validation, and streaming body size caps.
- **`backend/app/workers/` (`scheduler.py`, `tasks.py`, `celery_app.py`):** Stateless DB-driven scheduler (`FOR UPDATE SKIP LOCKED`), Celery worker tasks with `dispatch_id` idempotency, bounded retries, and scheduled retention cleanup.
- **`backend/app/services/`:** Incident state transitions (`check_processor.py`), pluggable notification providers (`notifications.py`), HMAC-signed remediation with cooldown & hourly budget (`remediation.py`), and secret-redacted audit logging (`audit.py`).
- **`demo-target/`:** Isolated FastAPI target service with switchable `/health` states (`healthy`, `degraded`, `down`) and HMAC/replay-verifying `/remediate` webhook endpoint.

## 7. Technology Selection Rationale
- **FastAPI + Pydantic v2:** Type-safe validation, async I/O, automatic OpenAPI docs.
- **PostgreSQL + Alembic + SQLAlchemy 2.0:** ACID state transitions, `FOR UPDATE SKIP LOCKED` scheduler concurrency safety, versioned schema migrations.
- **Celery + Redis:** Proven decoupled task queue allowing worker pods to scale independently of API pods.
- **Argon2id + Fernet + HMAC-SHA256:** Memory-hard password hashing, symmetric at-rest encryption for provider secrets, cryptographic authenticity & replay resistance for remediation webhooks.
- **Prometheus + Grafana + Loki + Alloy:** Industry-standard open-source metrics, dashboards, and centralized JSON log aggregation.

## 8. DevOps Lifecycle Mapping
| Stage | Implementation in PulseGuard |
|---|---|
| Plan & Design | ADRs (`docs/decisions/`), Threat Model (`docs/SECURITY_THREAT_MODEL.md`), Schema (`docs/DATABASE.md`) |
| Code & Test | `pytest` (unit/API/security/E2E), `vitest`, `ruff`, `mypy`, `eslint`, `tsc` |
| Build & Package | Multi-stage non-root Dockerfiles (`docker/`), locked dependencies (`requirements.lock`, `package-lock.json`) |
| Secure (DevSecOps) | Gitleaks, Bandit, `pip-audit`, `npm audit`, Trivy FS & image scans, CycloneDX SBOM |
| Release | GHCR immutable SHA-tagged images (`.github/workflows/release.yaml`) |
| Deploy & GitOps | Helm chart (`deploy/helm/pulseguard`) + Argo CD (`deploy/argocd/`) + optional AWS Terraform (`terraform/`) |
| Operate & Observe | `/health/*`, `/metrics`, Prometheus alerts, Alertmanager, Loki + Alloy, 4 Grafana dashboards, Runbooks |

## 9. Security Considerations
- **SSRF & DNS Rebinding:** Resolved via custom `httpcore.AsyncNetworkBackend` pinning the validated IP directly on TCP connect + K8s `NetworkPolicy` egress restrictions blocking private & metadata CIDRs.
- **Cross-User Isolation:** Enforced on every endpoint via `user_id == current_user.id` scoping and verified across all resource types in `test_auth_and_isolation.py`.
- **Production Fail-Safe:** `Settings` refuses startup in `APP_ENV=production` if placeholder keys, insecure cookies, wildcard CORS, or dev SSRF allowlists remain active.

## 10. Test Strategy and Actual Observed Local Results
Executed locally in this environment (SQLite + `fakeredis` backend mode and jsdom frontend mode, as Docker/Postgres/Redis daemons are not installed locally):
- **Backend tests (`pytest tests -v`):** 54 passed (config validation, auth/revocation, cross-user isolation, monitor CRUD/pagination/summary, SSRF & DNS rebinding IP pinning, incident state machine, Console/Slack/Discord/SMTP notifications, HMAC remediation cooldown/budget, scheduler & retention cleanup, full E2E smoke with `demo-target`).
- **Demo Target tests (`pytest tests -v`):** 1 passed (health toggle, unsigned rejection, HMAC verification, replay protection).
- **Backend static/security analysis:** `ruff check app tests` (0 errors), `mypy app` (0 issues across 47 files), `bandit -r app` (0 issues, 0 skips), `pip-audit` (0 known vulnerabilities after upgrading FastAPI, PyJWT, python-multipart, setuptools, pytest).
- **Frontend quality & tests:** `eslint .` (0 errors, 0 warnings), `vitest` (5 passed), `tsc -b && vite build` (succeeded), `npm audit --omit=dev` (0 high/critical runtime vulnerabilities after upgrading `react-router-dom`).

### Measurements Requiring Live Runtime Environment
- End-to-end Docker Compose container startup timings: `[TO BE MEASURED ON DOCKER HOST]`
- PostgreSQL + Redis CI integration test duration: `[TO BE MEASURED IN GITHUB ACTIONS]`
- Kubernetes worker HPA scaling response time under load: `[TO BE MEASURED ON KIND/MINIKUBE]`
- API P95 latency and throughput under sustained load: `[TO BE MEASURED WITH PROMETHEUS/GRAFANA]`

## 11. Known Limitations
1. Single-replica scheduler in minimal local Kubernetes profile (multi-replica scheduler relies on PostgreSQL `FOR UPDATE SKIP LOCKED`, while retention timing uses per-process monotonic intervals).
2. Local development test runs used SQLite + `fakeredis`; PostgreSQL-specific `FOR UPDATE SKIP LOCKED` locking and live container healthchecks require Docker/CI PostgreSQL execution.
3. Two moderate severity advisories remain in `react-router` (v6.30.6) dev/runtime dependency graph requiring a major jump to v7; evaluated as low risk in PulseGuard's client-side SPA without SSR hydration or untrusted redirect parameters.

## 12. Future Enhancements
- Multi-region probe workers with regional latency breakdown.
- Dedicated Kubernetes remediation adapter scoped strictly to labeled `restartable=true` deployments without cluster-admin roles.
- Prometheus Adapter custom metric HPA scaling directly on `pulseguard_queue_depth`.
- External Secrets Operator / HashiCorp Vault integration for automated `FIELD_ENCRYPTION_KEY` rotation.
