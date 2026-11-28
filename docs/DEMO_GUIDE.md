# PulseGuard Live Demonstration Guide

Follow this script during final-year project evaluation. Scenarios clearly mark which checks ran locally without containers versus steps requiring Docker Engine, GitHub Actions, or a Kubernetes cluster.

---

## Scenario A — Normal Monitoring (Core Stack)
1. Start the application locally via Docker Compose:
   ```bash
   cp .env.example .env
   docker compose up --build -d
   ```
   *(Or run backend + frontend dev servers locally; core API + `demo-target` + SSRF + incident/remediation flows are already verified via `backend/tests/test_e2e_smoke.py`.)*
2. Open the Dashboard at `http://localhost:3000` and register an account (or run `docker compose exec api python -m app.seed` and sign in as `demo@pulseguard.local`).
3. Create a monitor:
   - Name: `Demo Target`
   - URL: `http://demo-target:8090/health`
   - Interval: `10` seconds, Failure threshold: `2`, Recovery threshold: `1`, Latency threshold: `500` ms.
4. Show the monitor transitioning to `UP`, real check history rows, measured uptime %, and response-time chart on `/monitors/:id`.

## Scenario B — Website Outage & Recovery
1. Configure a `Console / Local Log` notification channel on `/notifications` (works without Slack/SMTP credentials) and click **Test**.
2. Open `http://localhost:8090` (or `POST http://localhost:8090/control/mode` with `{"mode": "down"}`) and click **Simulate Outage (503)**.
3. After 2 checks (~20s), show:
   - Monitor transitions to `DOWN`.
   - One open incident appears on `/incidents`.
   - Worker logs show `console_notification_dispatched` (`incident_opened`).
4. Click **Set Healthy (200)** on `demo-target`.
5. On the next check, show the incident resolving automatically with exact `duration_seconds` and `incident_resolved` notification.

## Scenario C — Safe Signed Self-Healing Webhook
1. Navigate to `/remediation`, configure webhook `http://demo-target:8090/remediate` for the `Demo Target` monitor using `DEMO_REMEDIATION_SECRET` from `.env`.
2. Highlight that remediation starts **disabled by default** and requires the explicit confirmation dialog checkbox to enable.
3. Enable remediation, then trigger **Simulate Outage (503)** on `demo-target`.
4. Show that once 2 consecutive failures open the incident:
   - PulseGuard signs the JSON payload with `X-PulseGuard-Signature` (`sha256=...`), `X-PulseGuard-Timestamp`, and `X-PulseGuard-Event-Id`.
   - `demo-target` verifies the HMAC signature and replay window and restores itself to `healthy`.
   - Remediation Audit History records `succeeded` (`HTTP 200`), and the next check closes the incident.
5. Emphasize the security boundary: PulseGuard never executes arbitrary host commands; recovery is only possible when the service owner deploys an authorized, signature-verifying endpoint.

## Scenario D — CI/CD & DevSecOps *(Requires GitHub repository push)*
- Show `.github/workflows/ci.yaml`, `.github/workflows/security.yaml`, and `.github/workflows/release.yaml`.
- Highlight real SHA-pinned actions, Postgres/Redis service containers, Gitleaks, Bandit, `pip-audit`, `npm audit`, Trivy FS/image scans, and CycloneDX SBOM generation.
- *Status in local environment:* CI workflows are authored and locally checked at unit/lint/audit level; remote GitHub Actions execution is **not yet demonstrated** until pushed to GitHub.

## Scenario E — Kubernetes Self-Healing, Scaling, Rollout & Rollback *(Requires `kind`/`minikube`)*
- Exact commands are documented in [KUBERNETES.md](KUBERNETES.md) (`helm upgrade --install`, `kubectl delete pod`, `kubectl get hpa`, `helm rollback`).
- *Status in local environment:* **Not yet demonstrated** locally because Docker, `kubectl`, `helm`, and `kind`/`minikube` are not installed on this workstation.

## Scenario F — GitOps with Argo CD *(Requires local Kubernetes cluster)*
- Explain difference between CI (building & scanning immutable SHA-tagged images) and CD (Argo CD reconciling `deploy/helm/pulseguard` from Git).
- Commands in [GITOPS_ARGOCD.md](GITOPS_ARGOCD.md). *Status:* **Not yet demonstrated** locally due to absent K8s cluster.

## Scenario G — Observability *(Requires Docker Compose Observability Profile)*
1. Start with `docker compose -f compose.yaml -f compose.observability.yaml up --build -d`.
2. Open Grafana (`http://localhost:3001`), inspect all 4 provisioned dashboards (`Service Health`, `Monitoring Throughput`, `Worker & Queue Health`, `Incidents & Remediation`), and query Loki logs (`{service=~"api|worker|scheduler"}`).
3. Trigger a controlled outage and observe `pulseguard_monitor_checks_total{outcome="down"}`, `pulseguard_open_incidents`, and Prometheus alerts (`http://localhost:9090/alerts`).
- *Status:* Dashboards, alert rules, Prometheus/Loki/Alloy configs, and metric instrumentation are implemented and tested at unit/API `/metrics` level; live Grafana UI capture is **not yet demonstrated** locally due to absent Docker daemon.
