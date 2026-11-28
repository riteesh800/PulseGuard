# Operational Runbooks

## 1. API Returning 503 on `/health/ready`
- **Symptoms:** Load balancer marks API unready; `/health/live` still returns `200`, `/health/ready` shows `"database": "unavailable"` or `"redis": "unavailable"`.
- **Diagnosis:** Check `docker compose ps` or `kubectl get pods -n pulseguard`. Inspect `postgres` and `redis` logs.
- **Recovery:** Restart failed dependency (`docker compose restart postgres` / `redis`). API connection pooling (`pool_pre_ping=True`) reconnects automatically once dependencies return.

## 2. Scheduler Stalled (`PulseGuardSchedulerStalled` alert)
- **Symptoms:** Checks stop executing; `pulseguard_scheduler_last_poll_timestamp_seconds` stops advancing.
- **Diagnosis:** Inspect scheduler logs (`docker compose logs scheduler` or `kubectl logs deploy/scheduler -n pulseguard`). Check DB locks and Redis connectivity.
- **Recovery:** Restart scheduler container/pod. Because `next_check_at` lives in PostgreSQL, the scheduler resumes cleanly without losing monitor definitions.

## 3. Worker Queue Backlog (`PulseGuardQueueBacklog`)
- **Symptoms:** `pulseguard_queue_depth` rises continuously.
- **Diagnosis:** Check whether slow external endpoints are saturating concurrency or workers crashed.
- **Recovery:** Scale workers horizontally (`docker compose up -d --scale worker=4` or `kubectl scale deployment/worker -n pulseguard --replicas=4`) or verify HPA in Kubernetes.

## 4. Remediation Webhook Failing or Rate-Limited
- **Symptoms:** `remediation_events` shows `failed`, `cooldown_skipped`, `rate_limited`, or `ssrf_blocked`.
- **Diagnosis:** Inspect the Remediation Audit History table in the UI (or `/api/v1/remediations/events`) and check `response_summary` and `http_status_code`.
- **Recovery:**
  - `401` from receiver: verify `DEMO_REMEDIATION_SECRET` / HMAC secret matches on both PulseGuard and receiver, and check clock synchronization (`±300s` replay window).
  - `ssrf_blocked`: confirm target URL is not resolving to private/loopback/metadata IPs unless explicitly allowlisted in local development.
  - `rate_limited`: intentional action-budget protection against flapping endpoints; investigate target instability before raising `max_actions_per_hour`.

## 5. Suspected Secret Leak in Git
Follow the full procedure in [DEVSECOPS.md](DEVSECOPS.md#secret-exposure-incident--rotation-procedure): rotate live credentials immediately, re-encrypt DB fields with `MultiFernet`, and purge Git history with `git filter-repo`.
