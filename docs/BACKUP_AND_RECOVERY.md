# Backup, Recovery, and Data Retention

## Retention Policy

- `monitor_checks`: Configured via `CHECK_RETENTION_DAYS` (default: `30` days).
- `revoked_tokens`: Expired JWT revocation records (`expires_at < now()`) are pruned during the same sweep.
- Executed periodically by `cleanup_expired_data` scheduled by `app.workers.scheduler` every `RETENTION_CLEANUP_INTERVAL_SECONDS` (default `3600s`).
- Verified locally via `tests/test_scheduler_and_retention.py`.

## PostgreSQL Backup & Restore (Docker Compose)

> **Validation Note:** The helper scripts `scripts/backup-db.sh` and `scripts/restore-db.sh` follow standard `pg_dump -Fc` / `pg_restore` flows for the `postgres` Compose service; live container execution was not run in this environment because Docker is not installed locally.

### Create a Backup
```bash
./scripts/backup-db.sh backups/pulseguard-$(date +%Y%m%d-%H%M%S).dump
```

### Restore a Backup
1. Stop write services (`api`, `scheduler`, `worker`) so no concurrent writes occur during restore:
   ```bash
   docker compose stop api scheduler worker
   ```
2. Restore the dump file:
   ```bash
   ./scripts/restore-db.sh backups/pulseguard-20261128.dump
   ```
3. Run migrations (if restoring an older schema) and restart services:
   ```bash
   docker compose run --rm migrate
   docker compose up -d api scheduler worker
   ```

## Encryption Key Recovery Warning

`notification_channels.encrypted_config`, `remediation_configs.encrypted_webhook_url`, and `remediation_configs.encrypted_hmac_secret` are encrypted at rest with `FIELD_ENCRYPTION_KEY`. Back up `FIELD_ENCRYPTION_KEY` securely **outside** the PostgreSQL dump. Restoring a database backup without the matching `FIELD_ENCRYPTION_KEY` will prevent decrypting saved webhook/SMTP credentials.
