# PulseGuard — Comprehensive AI Agent Build Prompt

> **Project type:** Final-year engineering project focused on DevOps, DevSecOps, CI/CD, Infrastructure as Code, GitOps, observability, and self-healing operations  
> **Starting point:** Brand-new project. There is no existing codebase, repository, database, deployment, or configuration.  
> **Primary goal:** Build a working, demonstrable website/API monitoring platform, while making the DevOps lifecycle the central engineering focus—not an afterthought.

---

## 1. Your Role and Mission

Act as a **senior DevOps engineer, platform engineer, backend engineer, frontend engineer, security engineer, and technical architect** responsible for building this project from an empty directory.

You must **design, implement, test, document, and validate** PulseGuard. Do not only give me a plan, tutorial, sample snippets, or architecture diagram. Create the actual project files and working implementation in the current workspace.

Think carefully before making architectural decisions. Choose practical, maintainable technologies that a final-year student can run and demonstrate on a laptop. Prioritise correctness, security, reproducibility, automation, and clear documentation over unnecessary complexity.

### Non-negotiable working rules

1. **Start from zero.** Inspect the current workspace first. It may be empty. Do not assume that any application, repository, Docker setup, cloud account, or credentials already exist.
2. **Build in working phases.** Complete a small, testable milestone before moving to the next. Keep the application runnable throughout development.
3. **Actually run checks.** Run tests, linters, builds, Docker Compose validation, and applicable deployment validations. Do not claim that a check passed unless you executed it and inspected its result.
4. **Never fake infrastructure.** Do not label a manual step as automated, a Docker container as a Kubernetes deployment, or a simulated rollback as a real rollback. Clearly distinguish implemented, locally tested, and cloud-tested features.
5. **Keep it laptop-first and cost-conscious.** The default development and demonstration environment must run locally with open-source tools. Do not create paid cloud resources, run `terraform apply`, deploy to a paid service, or incur costs without my explicit approval.
6. **Do not require secrets to get started.** Provide `.env.example` with safe placeholders and local defaults. The project must start locally without Slack, email, cloud, or production credentials.
7. **Protect existing files.** Since this is a new project, create a clean structure. If the workspace is unexpectedly non-empty, inspect it and avoid overwriting unrelated files.
8. **Do not leave critical TODOs.** A feature described as implemented must work. For integrations that require external credentials, implement the integration, provide a local test/demo mode, and document the exact configuration required.
9. **No hard-coded secrets.** Never commit passwords, API tokens, signing keys, private keys, database credentials, or real `.env` files.
10. **Explain blockers precisely.** If an operation cannot be executed because a tool, Docker daemon, Kubernetes cluster, account, or credential is unavailable, state what was attempted, the exact blocker, and the command I should run. Continue with all work that can be completed locally.
11. **Do not ask me to make avoidable decisions.** Use the defaults in this prompt. Ask a question only when a missing decision genuinely blocks implementation.
12. Maintain a `docs/BUILD_PROGRESS.md` file with completed milestones, checks actually run, known limitations, and the next concrete task. Update it as you work.

---

## 2. Project Overview

### Project name

**PulseGuard — Self-Healing Website & API Health Monitor**

### Problem

Small development teams and independent developers may not know that their websites or APIs are down, slow, or returning errors until a user reports the problem. They need a simple, self-hosted way to monitor endpoints, view uptime history, receive alerts, and optionally trigger a safe recovery action.

### Product behaviour

A user signs in to PulseGuard and registers a website or API endpoint. PulseGuard schedules recurring HTTP/HTTPS checks in the background. It records response status, latency, and failures. The dashboard displays current status and historical performance. When a configured condition is met, PulseGuard creates an incident and sends an alert. Optionally, it can invoke a user-configured, allow-listed remediation webhook.

### Important scope clarification

PulseGuard is a monitoring and orchestration platform. It **cannot safely restart an arbitrary third-party server by itself**. Automated recovery is possible only when the monitored system owner has explicitly configured an authorised webhook or supported integration. Never pretend otherwise.

The initial remediation implementation must use a signed webhook to a controlled demo target. Do not execute arbitrary shell commands, accept arbitrary command strings, or expose a general-purpose remote command runner.

### Main user journey

1. A user creates an account and signs in.
2. The user adds an HTTP/HTTPS monitor with a name, URL, check interval, timeout, and alert thresholds.
3. PulseGuard schedules checks and worker processes execute them asynchronously.
4. Each result is stored in PostgreSQL.
5. The dashboard updates with status, latency, uptime, and recent check history.
6. When an endpoint becomes unavailable or crosses its configured latency threshold, PulseGuard opens an incident and sends a notification.
7. When the endpoint recovers, PulseGuard records recovery and sends a recovery notification.
8. If enabled, a configured remediation webhook can be triggered under safe limits, and the action is recorded in an audit log.
9. Operators can monitor PulseGuard itself through Prometheus, Grafana, and centralized logs.

---

## 3. Architecture and Technology Decisions

Use this stack unless a genuine compatibility issue makes a change necessary. If you change any major technology, record the reason in `docs/decisions/` before proceeding.

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | React + TypeScript + Vite | Responsive monitoring dashboard |
| Backend API | Python + FastAPI | Authentication, monitor management, history, incidents, configuration |
| Background jobs | Celery | Asynchronous monitoring jobs and notification/remediation tasks |
| Scheduler | Celery Beat or a separately managed scheduler process | Finds due monitors and queues checks |
| Queue / broker | Redis | Job queue and short-lived coordination data |
| Primary database | PostgreSQL | Users, monitors, checks, incidents, notification settings, audit records |
| ORM / migrations | SQLAlchemy + Alembic | Database models and version-controlled schema migrations |
| API validation | Pydantic | Request and response validation |
| Backend tests | Pytest | Unit, integration, security, and API tests |
| Frontend tests | Vitest + React Testing Library | Component and application tests |
| Frontend quality | ESLint + Prettier | Static checks and formatting |
| Containerization | Docker + Docker Compose | Reproducible local services |
| CI | GitHub Actions | Automated tests, checks, scans, and image builds |
| Image security | Trivy | Container and filesystem vulnerability scanning |
| Secret scanning | Gitleaks | Detect accidentally committed secrets |
| Python security / dependencies | Ruff, Bandit or equivalent, pip-audit | Code quality and dependency checks |
| JavaScript dependencies | npm audit or an equivalent dependency scanner | Dependency vulnerability checks |
| Kubernetes | Kubernetes using Minikube or kind for local use | Container orchestration, restart behaviour, scaling |
| Packaging | Helm | Repeatable Kubernetes installation and configuration |
| GitOps | Argo CD | Reconcile cluster state from Git |
| Infrastructure as Code | Terraform | Optional cloud infrastructure provisioning, with cost safeguards |
| Metrics | Prometheus | Application and infrastructure metrics |
| Dashboards | Grafana | Operational dashboards and visualisation |
| Logs | Loki + Grafana Alloy | Centralized structured logs |
| Optional alert routing | Alertmanager | Alerts about PulseGuard's own infrastructure |

### Version and dependency policy

- Select mutually compatible, currently supported versions when implementing the project.
- Pin runtime base-image versions and application dependencies; do not use unpinned `latest` tags for production images.
- Commit the dependency lock files.
- Prefer maintained libraries and official images.
- Document the versions actually selected in `docs/TECH_STACK.md`.
- Keep the same application configuration usable across local Docker Compose and Kubernetes environments.

### High-level system architecture

```mermaid
flowchart TD
    U[User / Browser] --> FE[React Dashboard]
    FE --> API[FastAPI REST API]
    API --> DB[(PostgreSQL)]
    API --> REDIS[(Redis)]
    SCHED[Scheduler] --> DB
    SCHED --> REDIS
    REDIS --> W[Celery Worker Pool]
    W --> TARGET[External Website / API]
    W --> DB
    W --> NOTIFY[Notification Service]
    W --> REM[Safe Remediation Webhook]
    NOTIFY --> SLACK[Slack / Discord / Email]
    API --> METRICS[Prometheus Metrics]
    W --> METRICS
    METRICS --> PROM[Prometheus]
    PROM --> GRAF[Grafana]
    API --> LOGS[Structured Logs]
    W --> LOGS
    LOGS --> LOKI[Loki via Alloy]
    LOKI --> GRAF
    GH[GitHub Repository] --> CI[GitHub Actions CI]
    GH --> ARGO[Argo CD]
    CI --> REG[Container Registry]
    REG --> K8S[Kubernetes]
    ARGO --> K8S
```

### Service boundaries

Implement the application as separate deployable services/processes:

- `frontend`: React dashboard.
- `api`: FastAPI web application.
- `scheduler`: schedules due monitor checks.
- `worker`: executes checks, processes results, and queues notifications/remediation.
- `postgres`: persistent relational database for local development.
- `redis`: job broker.
- `prometheus`, `grafana`, `loki`, `alloy`: observability services.

Do not split every small function into a microservice. This is a **small service-oriented system** with clear responsibilities and a realistic operational footprint.

---

## 4. Functional Requirements

Implement the following features with clear validation, error handling, tests, and documentation.

### 4.1 Authentication and user isolation

- User registration, login, logout, and current-user endpoint.
- Secure password hashing using a maintained password-hashing library.
- Use short-lived access credentials and a secure token/session approach. Prefer HttpOnly, Secure-in-production cookies where practical; document the chosen approach.
- Validate inputs and use safe error messages. Never return password hashes or secrets.
- Every monitor, check, incident, notification configuration, and remediation configuration must belong to a user or an explicitly designed owner scope.
- A user must never read, update, delete, or trigger actions on another user's records by changing an ID.
- Add automated cross-user isolation tests for every relevant API category.
- Add logout/token invalidation behaviour appropriate to the selected auth design.

### 4.2 Monitor management

Users must be able to:

- Create, list, view, update, pause, resume, and delete monitors.
- Give each monitor a display name and HTTP/HTTPS URL.
- Configure check interval, timeout, expected status codes, and latency threshold.
- View the last check result, last checked time, current state, and next expected check time.
- Filter and sort monitors by state and name.
- See validation errors for invalid or unsafe endpoints.

Initial defaults should be sensible and configurable, for example:

- Check interval: 60 seconds by default.
- Timeout: 5 seconds by default.
- Consecutive failures before opening an incident: 2 by default.
- Consecutive successes before closing an incident: 1 by default.
- Latency threshold: configurable per monitor.

Allow a 10-second interval for controlled demonstrations, but make interval limits configurable and protect the system from excessive polling. Do not imply that unlimited high-frequency monitoring is free or harmless.

### 4.3 Monitoring engine

For each check, record at least:

- Monitor ID.
- Check timestamp in UTC.
- Success/failure result.
- HTTP status code, when available.
- Response duration in milliseconds.
- Error category and safe error detail.
- Optional response-size measurement, if it can be collected safely.

Requirements:

- Use asynchronous HTTP I/O where appropriate.
- Apply connection and total request timeouts.
- Limit redirects and validate every redirect destination.
- Do not download large response bodies; read only what is necessary to verify the response and measure it safely.
- Handle DNS failures, connection errors, TLS errors, timeouts, invalid responses, and non-success status codes consistently.
- Define what counts as healthy using the monitor's expected status-code configuration.
- Store timestamps in UTC and display them in the user's local timezone in the frontend.
- Keep job execution idempotent where possible. Duplicate jobs must not create duplicate incidents or send repeated alerts.
- Implement bounded retries with backoff for transient internal task failures. Do not retry an endpoint so aggressively that it causes load or alert storms.
- Use database indexes and pagination for check history.
- Add a configurable retention policy for old check records. Retention cleanup must be scheduled, tested, and documented.

### 4.4 Incident detection and recovery

- Avoid opening an incident after one transient failure unless the user explicitly configures that behaviour.
- Open an incident after the configured number of consecutive failures.
- Close the incident after the configured number of consecutive successful checks.
- Record incident start, end, duration, triggering condition, and relevant check references.
- Track incident state, such as `open` and `resolved`.
- Avoid creating multiple open incidents for the same monitor and incident type.
- Record recovery as a separate event and send a recovery notification.

### 4.5 Notifications

Implement a notification abstraction so providers can be added without changing monitoring logic.

Required providers:

- Discord webhook.
- Slack incoming webhook.
- Email through configurable SMTP.

Requirements:

- Local development must work without real provider credentials. Add a console/log notification provider or a mock provider for demonstrations and tests.
- Validate and protect secrets. Never display a full webhook URL or SMTP password after it is saved.
- Send notifications asynchronously so a slow provider does not block a monitoring worker indefinitely.
- Apply retries, timeouts, rate limits, and deduplication/cooldown.
- Notify on incident opened and incident recovered.
- Include monitor name, URL, event type, timestamp, and useful diagnostic information without leaking secrets.
- Provide a test-notification action.
- Keep provider-specific code isolated behind a shared interface.

### 4.6 Safe remediation / self-healing

Implement a controlled webhook remediation mechanism.

- A user may configure a remediation webhook for a monitor.
- Remediation must be disabled by default.
- Trigger only on explicitly configured incident conditions and only after the configured failure threshold is met.
- Sign outgoing payloads using HMAC and include a timestamp and unique event ID to help the receiver reject forged or replayed requests.
- Apply strict request timeouts, retry limits, rate limits, cooldown periods, and an action budget per monitor.
- Record the attempt, result, response status, timestamp, and reason in an audit log.
- Never accept arbitrary shell commands, scripts, executable paths, or arbitrary Kubernetes resource names from users.
- Never expose an unauthenticated endpoint that can restart containers or run commands.
- Require explicit confirmation in the UI before enabling a remediation action.
- Provide a controlled demo target service with a documented test endpoint to demonstrate successful and failed remediation. It must be isolated from the host and must not expose dangerous host operations.
- Make it clear in the UI and documentation that actual recovery requires an endpoint controlled by the user.

A future Kubernetes-specific remediation adapter may be documented as an extension, but do not grant the application broad cluster-admin privileges. The first working implementation is the signed webhook adapter.

### 4.7 Dashboard

Build a polished, responsive dashboard with the following screens:

1. **Login / Register** — validation and clear error states.
2. **Overview** — total monitors, up, down, degraded/slow, open incidents, and recent activity.
3. **Monitors** — list, add, edit, pause/resume, and delete.
4. **Monitor details** — current state, response-time chart, uptime summary, recent check history, and incident timeline.
5. **Incidents** — open/resolved incidents and duration.
6. **Notifications** — provider configuration and test notification.
7. **Remediation** — configuration, enable/disable confirmation, and action history.
8. **Settings** — account settings and monitoring defaults where applicable.

UI requirements:

- Show loading, empty, success, and error states.
- Do not display fake or hard-coded uptime values. All dashboard statistics must come from actual API/database data.
- Use pagination or bounded result sizes for history.
- Provide understandable labels for `UP`, `DOWN`, `DEGRADED`, and `PAUSED` states.
- Make the app usable on laptop and mobile screens.
- Keep accessibility in mind: semantic HTML, keyboard navigation, labels, and adequate contrast.

---

## 5. Critical Security Requirements

Security is a core part of this project, not an optional finishing task. Include a threat model at `docs/SECURITY_THREAT_MODEL.md` and test the most important protections.

### 5.1 SSRF protection — highest priority

Because users can submit URLs and workers fetch them, PulseGuard could otherwise be abused to access internal services.

Implement strong Server-Side Request Forgery (SSRF) defences:

- Permit only `http` and `https` schemes.
- Reject credentials embedded in URLs, malformed URLs, and unsupported ports unless explicitly configured.
- Block loopback, private, link-local, multicast, reserved, unspecified, and other non-public destination IP ranges for normal user monitors.
- Validate DNS results before connecting; account for DNS rebinding and re-check destinations when following redirects.
- Disable redirects by default or follow only a small bounded number after validating each destination.
- Do not let a monitor access cloud metadata endpoints, internal databases, Redis, Docker sockets, Kubernetes APIs, or private network services.
- Do not trust the hostname string alone; validate resolved IP addresses.
- Add automated tests for localhost, private IPv4/IPv6, link-local addresses, metadata IPs, redirect-to-private-IP, unusual URL encodings, and DNS-resolution failures.
- Document any limitations of the chosen HTTP client and network-level mitigations.
- Where practical, add container/Kubernetes egress restrictions as defence in depth.

If safe DNS validation and connection handling cannot be implemented reliably with the chosen client, do not silently ship an unsafe URL-fetching implementation. Stop that feature, document the limitation, and implement a safe restricted mode until it is solved.

### 5.2 Other application security

- Enforce authentication and ownership checks server-side on every protected resource.
- Validate and normalize all user input.
- Use parameterized database access through the ORM.
- Apply request size limits and rate limiting to authentication and sensitive endpoints.
- Configure CORS with explicit allowed origins; do not use wildcard origins with credentials.
- Add secure headers and safe production cookie settings.
- Never expose stack traces, internal paths, tokens, or provider secrets in API responses.
- Store secrets in environment variables or a proper secret store; never commit them.
- Encrypt sensitive provider credentials at rest if they are persisted in the database. Keep the encryption key outside the database and document rotation/recovery implications.
- Use least-privilege database credentials and container users.
- Use read-only filesystems where practical and drop unnecessary Linux capabilities.
- Pin dependencies and scan for known vulnerabilities.
- Add audit logging for security-sensitive actions without logging secrets.
- Configure backup and restore procedures for PostgreSQL.

### 5.3 Demo-only versus production settings

Separate local/demo settings from production settings. Production mode must fail safely when required secrets or secure settings are missing. Do not use weak development defaults in a production deployment.

---

## 6. Repository Structure

Create a clean, understandable monorepo. Adjust only when there is a clear technical reason.

```text
pulseguard/
├── README.md
├── LICENSE
├── .gitignore
├── .dockerignore
├── .env.example
├── Makefile
├── compose.yaml
├── compose.observability.yaml
├── frontend/
│   ├── src/
│   ├── public/
│   ├── tests/
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.json
│   └── vite.config.ts
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── workers/
│   │   ├── monitoring/
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── alembic.ini
├── demo-target/
│   ├── app/
│   ├── tests/
│   └── Dockerfile
├── docker/
│   ├── api.Dockerfile
│   ├── worker.Dockerfile
│   └── frontend.Dockerfile
├── .github/
│   └── workflows/
│       ├── ci.yaml
│       ├── security.yaml
│       └── release.yaml
├── deploy/
│   ├── helm/pulseguard/
│   ├── argocd/
│   └── observability/
├── terraform/
│   ├── modules/
│   ├── environments/
│   └── README.md
├── monitoring/
│   ├── prometheus/
│   ├── grafana/dashboards/
│   ├── grafana/provisioning/
│   ├── loki/
│   └── alloy/
├── scripts/
│   ├── dev-up.sh
│   ├── dev-up.ps1
│   ├── test.sh
│   └── generate-dev-secrets.sh
└── docs/
    ├── ARCHITECTURE.md
    ├── TECH_STACK.md
    ├── API.md
    ├── DATABASE.md
    ├── LOCAL_DEVELOPMENT.md
    ├── DOCKER.md
    ├── CI_CD.md
    ├── DEVSECOPS.md
    ├── KUBERNETES.md
    ├── GITOPS_ARGOCD.md
    ├── TERRAFORM.md
    ├── OBSERVABILITY.md
    ├── SECURITY_THREAT_MODEL.md
    ├── BACKUP_AND_RECOVERY.md
    ├── RUNBOOKS.md
    ├── DEMO_GUIDE.md
    ├── BUILD_PROGRESS.md
    └── decisions/
```

Do not create empty placeholder directories merely to make the tree look complete. Add directories when implementing their contents.

---

## 7. DevOps Requirements — The Main Evaluation Focus

The project will be evaluated primarily on how well the DevOps lifecycle is designed, automated, demonstrated, and documented. Every DevOps tool must serve a real purpose in the working system.

### 7.1 Git workflow and repository hygiene

- Initialise a Git repository if one does not already exist.
- Add `.gitignore` rules for virtual environments, `node_modules`, build output, caches, local data, secrets, and IDE files.
- Add a `.dockerignore` for each relevant build context.
- Use a documented branch strategy: short-lived feature branches, pull requests, protected `main`, and required CI checks.
- Add a pull request template and issue template if useful.
- Use descriptive commits. Do not fabricate commit history or claim that branch protection is configured remotely if it cannot be configured from the current environment.
- Document repository settings that I must enable in GitHub.

### 7.2 Docker and Docker Compose

Create production-conscious, reproducible container images:

- Use multi-stage builds where appropriate.
- Use small, maintained base images and pin versions.
- Run application processes as non-root users.
- Use `.dockerignore` correctly.
- Avoid embedding secrets or development tools in production images.
- Add Docker health checks where meaningful.
- Use named volumes for PostgreSQL and any persistent local service data.
- Use internal Docker networks and expose only required ports.
- Add resource limits where supported by the Compose implementation.
- Separate development conveniences from production image behaviour.
- Use service health conditions or an explicit startup strategy so the API does not race the database.
- Run migrations as a controlled one-time step, not concurrently from every API replica.

`docker compose up --build` should bring up the application and its required dependencies locally. Provide a separate optional Compose profile or file for observability tools so a laptop with limited resources can start the core application first.

Provide Makefile commands such as:

```bash
make help
make dev
make down
make logs
make test
make lint
make migrate
make seed
make clean
```

Provide equivalent PowerShell instructions for Windows users where practical. Do not make destructive cleanup the default; explain exactly what `make clean` removes.

### 7.3 Continuous Integration — GitHub Actions

Create CI workflows that run on pull requests and pushes to the primary branch.

Minimum pipeline stages:

1. Checkout source.
2. Set up pinned Python and Node versions.
3. Install dependencies from lock files.
4. Run backend formatting/lint/type checks.
5. Run backend unit and integration tests with PostgreSQL and Redis service containers.
6. Run frontend lint, tests, and production build.
7. Validate Docker builds.
8. Run secret scanning and dependency/security scans.
9. Build versioned container images.
10. On an approved branch/tag, publish images to GitHub Container Registry (GHCR), only when repository permissions and credentials are configured.

Requirements:

- Use least-privilege workflow permissions.
- Pin third-party GitHub Actions to immutable commit SHAs where practical and document updates.
- Cache dependencies safely.
- Upload useful test reports and build artifacts.
- Fail the workflow when required tests or critical security checks fail.
- Keep pull-request CI safe for untrusted fork contributions; do not expose deployment secrets to forked PRs.
- Do not put registry credentials in source code.
- Use immutable image tags such as Git commit SHA for deployments. Avoid relying only on `latest`.
- Make deployment publishing a separate gated job from pull-request validation.

### 7.4 DevSecOps pipeline

Integrate practical security checks into CI:

- Gitleaks for secret detection.
- Trivy filesystem and container-image scans.
- Python dependency vulnerability scan.
- Node dependency vulnerability scan.
- Static analysis for Python.
- Generate a Software Bill of Materials (SBOM) for release images where feasible.
- Fail on critical findings and define/document the policy for high findings. Do not suppress findings merely to make the pipeline green.
- Add a documented vulnerability remediation process.
- Document how to rotate a secret if it is accidentally committed. Deleting it from the latest commit is not enough if it has entered Git history.

### 7.5 Kubernetes deployment

Provide a repeatable local Kubernetes deployment using Minikube or kind. Prefer Helm for parameterised deployment.

Kubernetes resources must include, as appropriate:

- Namespace.
- Deployments and Services for frontend, API, scheduler, and workers.
- ConfigMaps for non-secret configuration.
- Secret references for sensitive configuration; never commit real secret values.
- PostgreSQL and Redis for the local demo environment, or documented managed-service settings for a production-style environment.
- PersistentVolumeClaims for stateful local demo components.
- Readiness, liveness, and startup probes suited to the process.
- CPU and memory requests/limits.
- Rolling update strategy and a safe replica count where laptop resources permit.
- Horizontal Pod Autoscaler for workers, with metrics-server and the required metrics source documented.
- Pod disruption budget where replicas make it meaningful.
- Service accounts and least-privilege RBAC.
- Network policies where supported by the selected cluster CNI.
- Ingress configuration with local instructions.

Requirements:

- API, scheduler, and worker processes must be independently deployable and scalable.
- Demonstrate that Kubernetes restarts a deliberately crashed disposable worker pod.
- Demonstrate worker scaling under a controlled load test. Report the actual test setup and results.
- Demonstrate a rolling update and rollback using a real Kubernetes deployment. If the local environment cannot support a zero-downtime test, explain the limitation instead of claiming zero downtime.
- Provide commands for deploy, inspect, scale, rollout status, rollback, and teardown.
- Keep application settings external to images.
- Do not bake secrets into Helm values or ConfigMaps.
- Ensure only the required application endpoints are exposed.

Do not deploy a full Kubernetes cluster just to prove a checkbox. Keep local resource requirements realistic and document a minimal profile.

### 7.6 GitOps with Argo CD

- Create Argo CD application configuration that points to the Helm chart or Kubernetes configuration in this repository.
- Document how to install Argo CD in the local cluster.
- Configure automated sync only for the intended environment and describe pruning/self-healing implications.
- Demonstrate that a committed configuration/image-tag change is reconciled by Argo CD, if the local cluster is available.
- Demonstrate drift detection or manual drift correction.
- Keep secrets outside Git. Explain a suitable future secret-management approach; do not commit encrypted-looking but reversible placeholders as if they were secure.
- Clearly distinguish a local GitOps demonstration from production GitOps.

### 7.7 Infrastructure as Code — Terraform

Terraform must provision real infrastructure when intentionally applied; do not create meaningless Terraform files just for appearance.

Implement an **optional cloud environment** with these safeguards:

- Default to a non-production environment and make the chosen cloud provider/resource design explicit.
- Use variables for region, instance size, allowed SSH CIDRs, key references, and environment name.
- Never hard-code cloud credentials or private keys.
- Restrict inbound access; SSH must not be open to the whole internet by default.
- Add tags/labels for ownership and cost tracking.
- Include `terraform fmt`, `validate`, and a documented plan review process.
- Include outputs that do not expose secrets.
- Include a teardown procedure and clearly document resources that may continue to incur charges.
- Do not execute `terraform apply` or create cloud resources without explicit user approval.
- Do not claim the cloud deployment is tested unless it was actually provisioned and verified.

For a student demonstration, local Docker Compose and local Kubernetes are the default. The Terraform cloud environment is an optional extension and must not block local development.

### 7.8 Observability — metrics, logs, dashboards, alerts

PulseGuard must monitor itself as well as external targets.

**Metrics:** expose a protected/internal Prometheus metrics endpoint and implement useful metrics, including:

- API request count, latency, and error rates.
- Monitor checks executed and outcomes.
- Check response-time histogram.
- Worker task count, failure count, and duration.
- Queue depth or a reliable queue-health indicator.
- Scheduler delay or missed scheduling indicator.
- Open incident count.
- Notification and remediation attempt outcomes.
- Process/system metrics where appropriate.

Do not use user IDs, full URLs, tokens, or other unbounded/high-cardinality data as Prometheus labels.

**Logs:**

- Emit structured JSON logs in deployed environments.
- Include timestamp, severity, service name, request/correlation ID, and relevant event ID.
- Avoid logging passwords, auth tokens, webhook secrets, full sensitive headers, or unnecessary query strings.
- Make API and worker logs available through Loki and Grafana Alloy.

**Dashboards:** create importable/provisioned Grafana dashboards for:

1. PulseGuard service health.
2. Monitoring throughput and target response times.
3. Worker and queue health.
4. Incidents, notifications, and remediation activity.

**Alerts:** define practical alert rules for API failure rate, worker unavailability, queue backlog, elevated latency, and unavailable infrastructure components. Provide Alertmanager configuration examples. Use safe local demo routes and do not require a real paging service.

All dashboards must use real collected metrics. Never include screenshots or charts populated with invented measurements.

### 7.9 Reliability and operations

- Define liveness versus readiness correctly. A dependency outage should not necessarily cause every API process to restart endlessly.
- Use connection pooling and sane pool limits.
- Set timeouts on network operations.
- Handle Redis and PostgreSQL temporary unavailability gracefully.
- Ensure retries are bounded and do not multiply traffic uncontrollably.
- Add database backup and restore instructions, and validate a local restore procedure if possible.
- Add structured shutdown handling for workers.
- Add a runbook for common failures.
- Document the system's known single points of failure and what would be needed for production high availability.

---

## 8. Database Design

Design and document the relational schema before implementing it. At minimum, consider these entities:

- `users`
- `monitors`
- `monitor_checks`
- `incidents`
- `notification_channels`
- `notification_events`
- `remediation_configs`
- `remediation_events`
- `audit_logs`

Requirements:

- Use UUIDs or another safe, consistent primary-key strategy.
- Add ownership relationships and foreign-key constraints.
- Add indexes for monitor ownership, due checks, history queries, incident status, and timestamps.
- Use UTC timestamps.
- Define deletion behaviour explicitly. Deleting a user or monitor must not leave unexpected orphan records or expose other users' data.
- Keep high-volume check history separate from current monitor state so the dashboard does not need to scan the entire history table for every request.
- Use Alembic migrations from the first schema version.
- Do not rely on automatic `create_all()` in production.
- Add test data only through an explicit development seed command.
- Document retention and backup implications.

---

## 9. API Design

Create a versioned REST API under `/api/v1` and publish OpenAPI documentation.

Suggested endpoint groups:

```text
/api/v1/auth/register
/api/v1/auth/login
/api/v1/auth/logout
/api/v1/auth/me

/api/v1/monitors
/api/v1/monitors/{monitor_id}
/api/v1/monitors/{monitor_id}/pause
/api/v1/monitors/{monitor_id}/resume
/api/v1/monitors/{monitor_id}/checks
/api/v1/monitors/{monitor_id}/incidents

/api/v1/incidents
/api/v1/notifications/channels
/api/v1/notifications/channels/{channel_id}/test
/api/v1/remediations
/api/v1/remediations/{remediation_id}/test
/api/v1/remediations/{remediation_id}/enable
/api/v1/remediations/{remediation_id}/disable

/health/live
/health/ready
/metrics
```

This is a suggested contract, not permission to expose every route publicly. Protect routes appropriately.

API requirements:

- Consistent response and error formats.
- Correct HTTP status codes.
- Request/response schemas.
- Pagination for history and lists.
- Ownership enforcement.
- Rate limiting for auth, test-notification, and remediation actions.
- OpenAPI examples and API usage documentation.
- Avoid exposing internal exception details.

---

## 10. Test Strategy and Quality Gates

Tests are required at every layer. Do not defer all tests to the end.

### Backend

- Unit tests for URL validation, probe execution, state transitions, incident logic, threshold calculations, deduplication, and signing of remediation webhooks.
- API tests for authentication, authorization, CRUD, validation, pagination, and error paths.
- Integration tests using PostgreSQL and Redis.
- Security tests for SSRF and cross-user access.
- Worker tests for task retries, idempotency, and provider failures.

### Frontend

- Component tests for core screens and forms.
- Tests for loading, empty, success, and error states.
- Tests that prevent displaying fake/static monitor results.
- Authentication and protected-route tests.

### End-to-end

Add a small repeatable end-to-end smoke test that:

1. Starts the local services.
2. Registers or authenticates a test user.
3. Creates a monitor for the included demo target.
4. Triggers or waits for a check.
5. Confirms the result is saved and visible through the API.
6. Simulates a controlled outage.
7. Confirms an incident opens and a mock notification is recorded.
8. Restores the demo target and confirms the incident resolves.
9. Tests the signed remediation demo flow if enabled.

Do not make end-to-end tests depend on random public websites or real external notification accounts.

### Quality gates

A milestone is complete only when its relevant tests and checks pass. Record exact commands and results in `docs/BUILD_PROGRESS.md`.

---

## 11. Build Roadmap — Follow This Order

Do not attempt to build everything in one unstructured pass. Implement the milestones in order and keep the app working.

### Phase 0 — Workspace and design

- Inspect the workspace and available runtimes/tools.
- Create the repository structure and Git hygiene files.
- Write architecture, technology decisions, database design, threat model outline, and build progress file.
- Create `.env.example` and configuration validation.
- Add a root README with a realistic project description and milestone checklist.

**Exit criteria:** clean structure, recorded architecture decisions, no secrets, clear local startup plan.

### Phase 1 — Core application MVP

- Build the FastAPI backend and React frontend.
- Implement authentication and strict user data isolation.
- Implement PostgreSQL models and Alembic migrations.
- Implement monitor CRUD and dashboard screens.
- Implement Redis, scheduler, Celery worker, and real HTTP/HTTPS checks.
- Implement check history and current monitor state.
- Include the demo target service.
- Add unit, API, and integration tests.

**Exit criteria:** a user can sign in, add a monitor for the demo target, see real checks and history, and manage the monitor. Core services run with Docker Compose.

### Phase 2 — Incidents, notifications, remediation, and security

- Implement consecutive-failure and recovery state transitions.
- Implement incident history.
- Implement console/mock, Discord, Slack, and SMTP notification providers.
- Implement signed webhook remediation with strict controls and audit logs.
- Finish SSRF protections and security tests before enabling arbitrary user-submitted public URLs.
- Add rate limits, secret handling, secure headers, and production configuration checks.

**Exit criteria:** controlled outage and recovery can be demonstrated locally; incident notifications and remediation attempts are recorded; critical security tests pass.

### Phase 3 — Docker quality and CI/CD

- Harden Dockerfiles and Compose setup.
- Add health checks, volumes, networks, and Makefile commands.
- Create GitHub Actions CI, security scans, image build, and optional GHCR release workflows.
- Add CI badges only after the real workflows exist.

**Exit criteria:** local setup is reproducible; CI runs the actual test/build/security commands; images build successfully.

### Phase 4 — Observability

- Add application metrics and structured logging.
- Add Prometheus, Grafana, Loki, and Alloy configuration.
- Create provisioned dashboards and alert rules.
- Add an observability Compose profile.

**Exit criteria:** dashboards show actual API, worker, queue, and monitor-check metrics; logs can be queried centrally; a controlled failure is visible.

### Phase 5 — Kubernetes and GitOps

- Build Helm chart and Kubernetes configuration.
- Deploy locally to Minikube or kind.
- Add probes, resource limits, PVCs, RBAC, network policies, autoscaling, and rollout configuration as supported.
- Install Argo CD locally and connect it to the repository path.
- Demonstrate pod restart, scaling, rollout, rollback, and GitOps reconciliation.

**Exit criteria:** the app runs on local Kubernetes and operations are demonstrated with real commands and observed results.

### Phase 6 — Terraform and cloud deployment option

- Implement an optional, cost-conscious Terraform environment.
- Add format, validation, and plan checks.
- Document cloud setup, access restrictions, estimated cost considerations, apply approval, and destroy procedures.
- Do not provision resources until I explicitly approve it.

**Exit criteria:** Terraform configuration validates and produces a reviewable plan when credentials/provider configuration are available. Cloud deployment remains clearly marked as untested until actually deployed.

### Phase 7 — Final validation and presentation readiness

- Run all local tests, linting, builds, scans, and configuration validations.
- Verify fresh setup from documented instructions.
- Complete architecture and deployment documentation.
- Prepare a demo script and a final-year-project explanation.
- Create diagrams that match the implementation.
- Prepare a limitations and future-work section.

**Exit criteria:** a new user can follow the documentation to run the local project and reproduce the main demo without needing undocumented manual changes.

---

## 12. Required Documentation and Final Deliverables

The repository must include useful, accurate documentation—not generic filler.

### Root README

Include:

- Project title and problem statement.
- Features and architecture summary.
- Technology stack.
- Architecture diagram.
- Prerequisites.
- Exact local setup steps.
- Environment variable setup.
- Start, stop, migrate, seed, test, and log commands.
- Local URLs and default ports.
- Demo workflow.
- CI/CD and DevSecOps overview.
- Kubernetes, Argo CD, and Terraform references.
- Screenshots only after the real application exists.
- Known limitations and future enhancements.

### Operational documentation

Write practical instructions for:

- Local Docker Compose setup.
- Database migrations and backups/restores.
- CI workflow and GHCR publishing.
- Vulnerability scanning and remediation.
- Kubernetes installation and deployment.
- Kubernetes scaling, rollout, and rollback.
- Argo CD installation and sync.
- Terraform plan/apply/destroy with explicit cost warnings.
- Metrics, logs, dashboards, and alerts.
- Incident troubleshooting and recovery.
- Secret creation and rotation.

### Final-year project documentation support

Prepare `docs/PROJECT_REPORT_NOTES.md` with accurate material for a report:

- Abstract.
- Problem statement.
- Objectives.
- Scope.
- Existing-system limitations.
- Proposed solution.
- Architecture and module descriptions.
- Technology selection rationale.
- DevOps lifecycle mapping.
- Security considerations.
- Test strategy and actual test results.
- Deployment and observability results.
- Limitations.
- Future enhancements.

Do not invent performance results, uptime claims, user counts, cloud deployments, or test outcomes. Leave clearly marked fields for measurements that require an actual experiment.

---

## 13. Demonstration Scenarios

Design the project so I can demonstrate the following scenarios live during a project review.

### Scenario A — Normal monitoring

- Start PulseGuard locally.
- Sign in and add the demo target.
- Show the scheduler and worker executing checks.
- Show real response times and history on the dashboard.

### Scenario B — Website outage and recovery

- Use the demo target's controlled failure switch.
- Show consecutive failures and incident creation.
- Show a mock/Discord/Slack alert, depending on available configuration.
- Restore the demo target.
- Show the monitor recovering and the incident resolving.

### Scenario C — Self-healing webhook

- Enable a signed webhook remediation action for the demo target.
- Trigger a controlled failure.
- Show the webhook request, signature verification, response, and audit event.
- Explain that production remediation must be explicitly configured by the service owner.

### Scenario D — CI/CD and security

- Push a feature branch or open a pull request.
- Show tests, linting, builds, secret scanning, and image vulnerability scanning in GitHub Actions.
- Show a release image tagged with a commit SHA, if registry credentials are configured.

### Scenario E — Kubernetes self-healing and scaling

- Deploy PulseGuard to a local Kubernetes cluster.
- Delete a disposable worker pod and show Kubernetes replacing it.
- Generate controlled queue load and demonstrate worker scaling if HPA metrics are available.
- Perform a rollout and rollback.

### Scenario F — GitOps

- Change a deployment value or image tag in Git.
- Show Argo CD detecting and reconciling the change.
- Explain the difference between CI building an image and CD/GitOps deploying it.

### Scenario G — Observability

- Show Grafana dashboards with real metrics.
- Query API/worker logs in Loki.
- Trigger a controlled failure and show the related metric/log/alert.

For any scenario that cannot be executed in the available environment, provide exact commands and clearly label it **not yet demonstrated**. Never stage fake screenshots or fabricated terminal output.

---

## 14. Acceptance Criteria — Definition of Done

The project is not complete merely because files exist. The following must be true or explicitly marked as blocked/unimplemented.

### Application

- [ ] User can register, log in, and log out.
- [ ] User data is isolated and cross-user access tests pass.
- [ ] User can create, edit, pause, resume, view, and delete monitors.
- [ ] Workers execute real HTTP/HTTPS checks through Redis-backed jobs.
- [ ] Results persist in PostgreSQL and appear in the dashboard.
- [ ] Incident opening and recovery logic works and is tested.
- [ ] Mock notifications work with no external credentials.
- [ ] Slack, Discord, and SMTP adapters are implemented and documented.
- [ ] Signed webhook remediation works against the controlled demo target.
- [ ] SSRF protections are implemented and security-tested.
- [ ] Retention cleanup is scheduled and tested.

### DevOps

- [ ] Docker Compose starts the core application from a clean setup.
- [ ] Application containers run as non-root where appropriate.
- [ ] GitHub Actions executes backend and frontend checks.
- [ ] Security scans run in CI and have documented failure policies.
- [ ] Container images build reproducibly and use immutable release tags.
- [ ] Helm/Kubernetes configuration is validated and documented.
- [ ] Local Kubernetes deployment works when the required cluster is available.
- [ ] Kubernetes restart, scaling, rollout, and rollback are demonstrated or clearly marked blocked.
- [ ] Argo CD application configuration exists and local GitOps flow is documented/demonstrated.
- [ ] Terraform configuration formats and validates; apply is approval-gated.
- [ ] Prometheus collects real metrics and Grafana dashboards display them.
- [ ] Loki receives application logs through Alloy.
- [ ] Backup/restore and troubleshooting runbooks are documented.

### Project quality

- [ ] No secrets are committed.
- [ ] No fabricated data, fake test results, or misleading deployment claims exist.
- [ ] No critical unresolved security issue is hidden or suppressed.
- [ ] README and setup instructions work from a clean checkout.
- [ ] Tests and quality checks have actual recorded results.
- [ ] Architecture diagrams match the final implementation.
- [ ] Known limitations and future work are documented.

---

## 15. Required Agent Execution and Reporting Format

Begin by inspecting the workspace and checking available tools (Python, Node, Docker, Git, and optionally Kubernetes/Terraform). Then start Phase 0 and continue implementing the project in order.

After each phase, report:

1. **Implemented:** concrete files/features created.
2. **Validation performed:** exact commands executed and whether they passed.
3. **Not validated:** anything that could not be tested and why.
4. **Security considerations:** protections added and remaining risks.
5. **Next milestone:** the next concrete implementation task.

At the end of each milestone, update `docs/BUILD_PROGRESS.md`.

### Important execution behaviour

- Do not stop after generating a project plan. Start creating the project.
- Do not generate the entire codebase as one enormous, untested dump.
- Do not skip tests to save time.
- Do not claim completion when an acceptance criterion is still missing.
- Do not ask me to copy code manually when you can create files directly in the workspace.
- Do not deploy to paid cloud infrastructure or run Terraform apply without my explicit approval.
- Prefer working commands and reproducible configuration over lengthy theoretical explanations.
- When a command fails, diagnose and fix it where possible instead of hiding the error.
- Keep the code beginner-readable and add comments where they clarify non-obvious operational or security decisions.

## Final instruction

Build **PulseGuard as a real, working DevOps-focused final-year project from an empty workspace**. The application is the workload; the primary engineering achievement is the complete, demonstrable lifecycle around it: Git workflow, containers, automated testing, DevSecOps, CI/CD, Kubernetes, GitOps, Terraform, observability, reliability, and safe self-healing.

Start with workspace inspection, then implement **Phase 0 and Phase 1**. Continue phase by phase, validating each milestone before moving forward. Be honest about what is implemented, tested locally, tested in Kubernetes, or actually deployed to cloud infrastructure.
