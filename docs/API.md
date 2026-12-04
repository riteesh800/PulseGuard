# PulseGuard REST API Reference

Base prefix: `/api/v1` (OpenAPI interactive docs available at `/docs` and `/redoc`).

## Authentication Model

- **Browser sessions:** `POST /api/v1/auth/register` and `POST /api/v1/auth/login` set `HttpOnly`, `SameSite=Lax` (`Secure=true` in production) cookies `pg_access_token` (15m) and `pg_refresh_token` (7d).
- **API / CLI clients:** Endpoints also accept `Authorization: Bearer <access_token>`.
- **Logout & Rotation:** `POST /api/v1/auth/logout` stores active token `jti` values in `revoked_tokens`, immediately invalidating them. `POST /api/v1/auth/refresh` rotates the refresh token.

## Endpoints

### Operational
| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health/live` | Public | Process liveness check |
| `GET` | `/health/ready` | Public | Verifies PostgreSQL and Redis connectivity |
| `GET` | `/metrics` | Bearer (`METRICS_AUTH_TOKEN`) | Prometheus exposition endpoint |

### Authentication (`/api/v1/auth`)
| Method | Path | Rate Limit | Description |
|---|---|---|---|
| `POST` | `/register` | 10/min | Register account and start session |
| `POST` | `/login` | 10/min | Authenticate email/password |
| `POST` | `/refresh` | 20/min | Rotate refresh token cookie |
| `POST` | `/logout` | User | Revoke access/refresh tokens and clear cookies |
| `GET` | `/me` | User | Fetch current user profile |
| `PATCH` | `/me` | User | Update name and default interval/timeout |

### Monitors (`/api/v1/monitors`)
| Method | Path | Description |
|---|---|---|
| `GET` | `/overview` | Real DB-derived monitor totals, open incidents, recent 10 checks |
| `GET` | `/` | Paginated list (`status`, `search`, `sort_by`, `sort_dir`, `page`, `page_size`) |
| `POST` | `/` | Create monitor (validates URL syntax, DNS, and SSRF policy) |
| `GET` | `/{monitor_id}` | Fetch single owned monitor |
| `PATCH` | `/{monitor_id}` | Update owned monitor |
| `POST` | `/{monitor_id}/pause` | Pause scheduled checks |
| `POST` | `/{monitor_id}/resume` | Resume scheduled checks |
| `POST` | `/{monitor_id}/trigger-check` | Enqueue immediate check (12/min rate limit) |
| `DELETE` | `/{monitor_id}` | Delete owned monitor and cascade history |
| `GET` | `/{monitor_id}/checks` | Paginated check history (`checked_at DESC`) |
| `GET` | `/{monitor_id}/summary` | Real uptime %, avg latency, and P95 latency |
| `GET` | `/{monitor_id}/incidents` | Paginated incidents for monitor |
| `GET` | `/{monitor_id}/risk` | ML anomaly detection & outage risk prediction |

### Incidents (`/api/v1/incidents`)
- `GET /api/v1/incidents?status=open|resolved&monitor_id=<uuid>&page=1&page_size=20`

### Notifications (`/api/v1/notifications`)
- `GET /channels` — list channels (always returns `masked_destination`, never raw secrets)
- `POST /channels` — create `console`, `slack`, `discord`, or `smtp` channel
- `PATCH /channels/{channel_id}` — update metadata or rotate secrets
- `DELETE /channels/{channel_id}` — delete channel
- `POST /channels/{channel_id}/test` — send test notification (5/min rate limit)
- `GET /events` — paginated delivery history

### Remediations (`/api/v1/remediations`) & Audit (`/api/v1/audit-logs`)
- `GET /remediations` — list remediation configs (masked URL, no HMAC secret)
- `POST /remediations` — create disabled-by-default config
- `PATCH /remediations/{remediation_id}` — update config (URL changes require re-confirmation)
- `POST /remediations/{remediation_id}/enable` — requires `{"confirmed": true}`
- `POST /remediations/{remediation_id}/disable` — disable remediation
- `POST /remediations/{remediation_id}/test` — queue signed test webhook (5/min rate limit)
- `DELETE /remediations/{remediation_id}` — delete config
- `GET /remediations/events` — paginated remediation audit history
- `GET /api/v1/audit-logs` — paginated user security audit logs

## Error Envelope

All errors return safe JSON messages with HTTP status codes (`401`, `403`, `404`, `409`, `413`, `422`, `429`, `500`, `503`) and never expose stack traces or database internals. On `500`, `request_id` is returned for log correlation.
