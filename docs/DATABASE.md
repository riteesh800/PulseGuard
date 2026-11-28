# PulseGuard Database Design

## Design Principles

1. **UUID Primary Keys:** Every entity uses UUID primary keys (`uuid.UUID`) to prevent sequential enumeration attacks alongside strict server-side ownership checks.
2. **UTC Timestamps:** All `DateTime(timezone=True)` columns store UTC timestamps (`datetime.now(timezone.utc)`). The frontend renders timestamps in the user's local browser timezone.
3. **Hot State vs. Cold History Separation:** Current monitor summary fields (`status`, `last_checked_at`, `last_status_code`, `last_response_time_ms`, `consecutive_failures`, `consecutive_successes`, `next_check_at`) live on `monitors`, avoiding full scans of `monitor_checks` on dashboard loads.
4. **Explicit Cascading & Ownership:** Deleting a user cascades cleanly through owned monitors, checks, incidents, notification channels, notification events, remediation configs, and remediation events. `audit_logs` uses `SET NULL` on `user_id` so security audit trails remain intact when accounts are removed.
5. **Schema Evolution:** All schema changes are managed strictly through Alembic migrations (`backend/migrations/`). Production never uses `Base.metadata.create_all()`.

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ monitors : owns
    users ||--o{ notification_channels : configures
    users ||--o{ remediation_configs : configures
    users ||--o{ audit_logs : performs
    users ||--o{ revoked_tokens : invalidates

    monitors ||--o{ monitor_checks : records
    monitors ||--o{ incidents : triggers
    monitors ||--o| remediation_configs : "optionally has"
    monitors ||--o{ remediation_events : executes

    incidents ||--o{ notification_events : generates
    incidents ||--o{ remediation_events : triggers
    notification_channels ||--o{ notification_events : delivers
    remediation_configs ||--o{ remediation_events : governs
```

## Tables and Indexes

### 1. `users`
- `id` (UUID, PK)
- `email` (String(255), Unique, Indexed, Not Null)
- `full_name` (String(120), Not Null)
- `password_hash` (String(255), Not Null — Argon2id)
- `is_active` (Boolean, Default True)
- `default_check_interval_seconds` (Integer, Default 60)
- `default_timeout_seconds` (Integer, Default 5)
- `created_at`, `updated_at` (DateTime TZ, UTC)

### 2. `revoked_tokens`
- `id` (UUID, PK)
- `jti` (String(64), Unique, Indexed, Not Null)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Indexed)
- `token_type` (String(16), Not Null — `access` | `refresh`)
- `expires_at` (DateTime TZ, Indexed, Not Null)
- `revoked_at` (DateTime TZ, Not Null)

### 3. `monitors`
- `id` (UUID, PK)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Not Null)
- `name` (String(120), Not Null)
- `url` (String(2048), Not Null)
- `method` (String(10), Default `GET`)
- `interval_seconds` (Integer, Default 60)
- `timeout_seconds` (Integer, Default 5)
- `expected_status_codes` (JSONB/JSON list of ints, Default `[200]`)
- `latency_threshold_ms` (Integer, Nullable — triggers `degraded` if exceeded)
- `failure_threshold` (Integer, Default 2)
- `recovery_threshold` (Integer, Default 1)
- `status` (String(20), Default `pending` — `pending` | `up` | `degraded` | `down` | `paused`)
- `is_paused` (Boolean, Default False)
- `consecutive_failures` (Integer, Default 0)
- `consecutive_successes` (Integer, Default 0)
- `last_checked_at` (DateTime TZ, Nullable)
- `next_check_at` (DateTime TZ, Not Null)
- `last_status_code` (Integer, Nullable)
- `last_response_time_ms` (Float, Nullable)
- `last_error` (String(512), Nullable)
- `created_at`, `updated_at` (DateTime TZ, UTC)
- **Indexes:**
  - `ix_monitors_user_id_status` (`user_id`, `status`)
  - `ix_monitors_due` (`is_paused`, `next_check_at`)

### 4. `monitor_checks`
- `id` (UUID, PK)
- `monitor_id` (UUID, FK -> `monitors.id` ON DELETE CASCADE, Not Null)
- `dispatch_id` (UUID, Unique, Nullable — ensures idempotent Celery execution)
- `checked_at` (DateTime TZ, Not Null)
- `success` (Boolean, Not Null)
- `is_degraded` (Boolean, Default False)
- `status_code` (Integer, Nullable)
- `response_time_ms` (Float, Nullable)
- `response_size_bytes` (Integer, Nullable)
- `error_category` (String(64), Nullable — `timeout`, `dns_error`, `tls_error`, `connection_error`, `ssrf_blocked`, `status_mismatch`, `invalid_response`)
- `error_detail` (String(512), Nullable)
- **Indexes:**
  - `ix_monitor_checks_monitor_checked_at` (`monitor_id`, `checked_at` DESC)
  - `ix_monitor_checks_checked_at` (`checked_at` — supports fast retention cleanup)

### 5. `incidents`
- `id` (UUID, PK)
- `monitor_id` (UUID, FK -> `monitors.id` ON DELETE CASCADE, Not Null)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Not Null)
- `status` (String(20), Default `open` — `open` | `resolved`)
- `incident_type` (String(40), Default `availability` — `availability` | `latency`)
- `trigger_condition` (String(255), Not Null)
- `opening_check_id` (UUID, FK -> `monitor_checks.id` ON DELETE SET NULL, Nullable)
- `closing_check_id` (UUID, FK -> `monitor_checks.id` ON DELETE SET NULL, Nullable)
- `started_at` (DateTime TZ, Not Null)
- `resolved_at` (DateTime TZ, Nullable)
- `duration_seconds` (Integer, Nullable)
- `failure_count` (Integer, Default 1)
- **Indexes:**
  - `ix_incidents_user_status` (`user_id`, `status`, `started_at` DESC)
  - `ix_incidents_monitor_status` (`monitor_id`, `status`)
  - Partial unique index (PostgreSQL) / service guard ensuring at most one `open` incident per `(monitor_id, incident_type)`.

### 6. `notification_channels`
- `id` (UUID, PK)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Not Null)
- `name` (String(120), Not Null)
- `provider` (String(32), Not Null — `console` | `slack` | `discord` | `smtp`)
- `is_enabled` (Boolean, Default True)
- `encrypted_config` (Text, Not Null — Fernet-encrypted JSON containing webhook URL or SMTP credentials)
- `masked_destination` (String(255), Not Null — safe display value, e.g. `https://hooks.slack.com/...****abcd` or `alerts@example.com`)
- `created_at`, `updated_at` (DateTime TZ)
- **Index:** `ix_notification_channels_user_id` (`user_id`)

### 7. `notification_events`
- `id` (UUID, PK)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Not Null)
- `channel_id` (UUID, FK -> `notification_channels.id` ON DELETE CASCADE, Not Null)
- `incident_id` (UUID, FK -> `incidents.id` ON DELETE SET NULL, Nullable)
- `monitor_id` (UUID, FK -> `monitors.id` ON DELETE CASCADE, Nullable)
- `event_type` (String(32), Not Null — `incident_opened` | `incident_resolved` | `test`)
- `dedup_key` (String(128), Nullable, Indexed)
- `status` (String(24), Not Null — `queued` | `sent` | `failed` | `suppressed`)
- `attempts` (Integer, Default 0)
- `error_message` (String(512), Nullable)
- `payload_summary` (Text, Not Null — non-secret summary)
- `created_at`, `sent_at` (DateTime TZ)

### 8. `remediation_configs`
- `id` (UUID, PK)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Not Null)
- `monitor_id` (UUID, FK -> `monitors.id` ON DELETE CASCADE, Unique, Not Null)
- `name` (String(120), Not Null)
- `encrypted_webhook_url` (Text, Not Null)
- `masked_webhook_url` (String(255), Not Null)
- `encrypted_hmac_secret` (Text, Not Null)
- `is_enabled` (Boolean, Default False — explicitly disabled by default)
- `confirmed_by_user` (Boolean, Default False)
- `confirmed_at` (DateTime TZ, Nullable)
- `trigger_on` (String(32), Default `down`)
- `cooldown_seconds` (Integer, Default 300)
- `max_actions_per_hour` (Integer, Default 6)
- `timeout_seconds` (Integer, Default 5)
- `last_triggered_at` (DateTime TZ, Nullable)
- `created_at`, `updated_at` (DateTime TZ)

### 9. `remediation_events`
- `id` (UUID, PK)
- `event_id` (UUID, Unique, Not Null — sent in `X-PulseGuard-Event-Id`)
- `user_id` (UUID, FK -> `users.id` ON DELETE CASCADE, Not Null)
- `remediation_config_id` (UUID, FK -> `remediation_configs.id` ON DELETE CASCADE, Not Null)
- `monitor_id` (UUID, FK -> `monitors.id` ON DELETE CASCADE, Not Null)
- `incident_id` (UUID, FK -> `incidents.id` ON DELETE SET NULL, Nullable)
- `trigger_reason` (String(255), Not Null)
- `status` (String(24), Not Null — `queued` | `succeeded` | `failed` | `rate_limited` | `cooldown_skipped` | `ssrf_blocked`)
- `http_status_code` (Integer, Nullable)
- `attempts` (Integer, Default 0)
- `response_summary` (String(512), Nullable)
- `created_at`, `completed_at` (DateTime TZ)
- **Index:** `ix_remediation_events_config_created` (`remediation_config_id`, `created_at` DESC)

### 10. `audit_logs`
- `id` (UUID, PK)
- `user_id` (UUID, FK -> `users.id` ON DELETE SET NULL, Nullable, Indexed)
- `action` (String(64), Not Null, Indexed)
- `resource_type` (String(64), Not Null)
- `resource_id` (String(64), Nullable)
- `outcome` (String(24), Not Null — `success` | `denied` | `failure`)
- `ip_address` (String(64), Nullable)
- `details` (JSON, Nullable — strictly redacted of secrets/tokens)
- `created_at` (DateTime TZ, Indexed, Not Null)

## Retention & Backup Implications

- `monitor_checks` grows linearly (`monitors * checks_per_day`). Default retention (`CHECK_RETENTION_DAYS=30`) periodically deletes records older than the configured threshold in bounded batches.
- `revoked_tokens` rows older than `expires_at` are purged during the same retention sweep.
- Backups use `pg_dump` in custom format (`-Fc`) so point-in-time snapshots can be restored with `pg_restore` into a clean instance (documented and tested in `docs/BACKUP_AND_RECOVERY.md`).
