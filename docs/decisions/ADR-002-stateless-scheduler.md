# ADR-002: Stateless Database-Driven Scheduler vs. File-Backed Celery Beat

- **Status:** Accepted
- **Date:** 2026-11-28
- **Decision Makers:** PulseGuard Engineering Team

## Context

PulseGuard must schedule per-monitor HTTP/HTTPS checks at user-configured intervals (ranging from 10 seconds in demo mode up to 24 hours) as well as periodic retention cleanup. Containers should run with read-only root filesystems where practical (`securityContext.readOnlyRootFilesystem: true`).

Standard Celery Beat stores a local `celerybeat-schedule` shelf/dbm file on disk and is designed around static periodic intervals rather than thousands of dynamic per-monitor `next_check_at` timestamps.

## Decision

Implement a **separately managed stateless scheduler process** (`python -m app.workers.scheduler`) that:

1. Polls PostgreSQL every `SCHEDULER_POLL_INTERVAL_SECONDS` (default: 5s).
2. Claims due active monitors atomically using `SELECT ... FOR UPDATE SKIP LOCKED` where `status != 'paused'` and `next_check_at <= now()`.
3. Advances `next_check_at = now() + interval_seconds` inside the same database transaction before enqueuing the Celery task `execute_monitor_check` onto Redis.
4. Enforces idempotent dispatch keys (`dispatch_id = uuid4`) and exposes Prometheus scheduler health/lag metrics (`pulseguard_scheduler_delay_seconds`, `pulseguard_scheduler_dispatched_total`).
5. Triggers periodic maintenance tasks (`cleanup_expired_checks`, `cleanup_expired_revoked_tokens`) on a monotonic cadence.

## Consequences

- **Read-only filesystem friendly:** No writable `celerybeat-schedule` disk file is needed.
- **No duplicate bursts on restart:** `next_check_at` persists in PostgreSQL.
- **Safe horizontal scaling:** `FOR UPDATE SKIP LOCKED` prevents double-scheduling if two scheduler replicas overlap during a rolling update.
- **Single clear dependency:** Requires PostgreSQL and Redis availability; handles transient DB/Redis outages with bounded backoff instead of crashing endlessly.
