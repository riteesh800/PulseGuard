# PulseGuard Security Threat Model

## Scope and Trust Boundaries

PulseGuard accepts user-supplied URLs, webhook destinations, and credentials, and executes outbound HTTP requests from worker containers. This creates four critical trust boundaries:

1. **Browser / API Client -> FastAPI API** (untrusted input, authentication, authorization, CSRF, rate limits).
2. **FastAPI API -> PostgreSQL / Redis** (SQL injection prevention, encrypted secrets at rest, least-privilege DB user).
3. **Celery Worker -> Arbitrary Target Endpoints** (SSRF, DNS rebinding, redirect abuse, large payload DoS, slowloris timeouts).
4. **Celery Worker -> Notification & Remediation Receivers** (SSRF, credential leakage, HMAC spoofing, replay attacks, action storms).

## Threat Matrix (STRIDE)

| Threat | Category | Attack Vector | Mitigation in PulseGuard | Verification |
|---|---|---|---|---|
| **SSRF to internal/cloud metadata services** | Elevation / Info Disclosure | User registers `http://169.254.169.254/latest/meta-data/`, `http://127.0.0.1:6379/`, `http://[::ffff:127.0.0.1]/`, or octal/hex IP encodings | `app/monitoring/ssrf.py` strictly allows `http`/`https`, rejects credentials/bad ports, resolves DNS, converts IPv4-mapped IPv6, blocks all non-public IP ranges, pins resolved IP in `httpcore` `connect_tcp` | Automated security unit tests covering IPv4/IPv6 loopback, RFC1918, metadata, `::ffff:` mapped, malformed URLs |
| **DNS Rebinding (TOCTOU)** | Spoofing / SSRF | DNS returns public IP during validation and `127.0.0.1` microseconds later on connect | Custom `SSRFProtectedNetworkBackend` pins the single validated IP directly into `connect_tcp` while preserving SNI and `Host` header | Unit test mocking DNS resolution + network backend IP pinning |
| **SSRF via HTTP Redirect** | Elevation / Bypass | Public URL responds `302 Found` with `Location: http://169.254.169.254/` | `follow_redirects=False`; each redirect up to `MAX_REDIRECTS=3` is re-validated through `validate_and_resolve_url` | Automated redirect-to-private-IP test |
| **Cross-User Data Access (IDOR)** | Info Disclosure / Tampering | Authenticated User B queries or modifies User A's monitor/incident/channel/remediation by UUID | Every query scopes `.where(Model.user_id == current_user.id)` server-side; returns `404` without leaking existence | Dedicated cross-user isolation tests for every API group |
| **Credential / Token Theft** | Spoofing | XSS reads JWT from `localStorage`, or weak passwords cracked | Argon2id password hashing; JWTs stored in `HttpOnly`, `SameSite=Lax`, `Secure` (prod) cookies; `jti` revocation on logout | Auth tests verifying cookie flags and post-logout token rejection |
| **Webhook Secret & SMTP Exposure** | Info Disclosure | DB dump or API response leaks Slack webhook or SMTP password | Secrets encrypted at rest via Fernet (`FIELD_ENCRYPTION_KEY` stored outside DB); API returns only `masked_destination` / `masked_webhook_url` | API response assertions + DB encryption tests |
| **Remediation Spoofing / Replay / Action Storm** | Tampering / DoS | Forged POST to target `/remediate`, replayed request, or flap-triggered restart loop | HMAC-SHA256 signature (`X-PulseGuard-Signature`), timestamp window (`X-PulseGuard-Timestamp`), unique `X-PulseGuard-Event-Id`, cooldowns, hourly action budget, explicit UI confirmation, disabled by default | Remediation unit tests + `demo-target` replay/signature tests |
| **Response Memory Exhaustion** | Denial of Service | Target streams 100 MB response body or hangs indefinitely | Strict connect + total request timeouts; streaming body read capped at `MAX_RESPONSE_BODY_BYTES` (64 KiB) | Probe unit test with oversized/slow response |
| **Weak Production Defaults** | Misconfiguration | Production deployed with dev placeholder JWT key or `COOKIE_SECURE=false` | Startup settings validator refuses to boot in `APP_ENV=production` if placeholders, short keys, insecure cookies, or demo SSRF allowlists are active | Config validation unit tests |
| **Container & Cluster Escape** | Elevation | Compromised worker escapes container or scans cluster internal pods | Non-root container users, dropped capabilities, read-only root FS where practical, K8s `NetworkPolicy` blocking RFC1918/metadata egress from workers | Dockerfile audit + K8s `NetworkPolicy` manifests |

## Secret Key Rotation & Limitations

- **Field Encryption Key (`FIELD_ENCRYPTION_KEY`):** Stored outside PostgreSQL via environment variables or Kubernetes Secrets. Rotating this key requires re-encrypting `notification_channels.encrypted_config` and `remediation_configs.encrypted_webhook_url` / `encrypted_hmac_secret` using `MultiFernet` or a key-rotation migration script. Loss of the key makes persisted webhook URLs and SMTP passwords unrecoverable (channels must be re-entered).
- **SSRF Network-Layer Caveat:** Application-level IP pinning protects against Python-client SSRF, including DNS rebinding. However, container/Kubernetes egress `NetworkPolicy` (blocking access to cluster metadata, PostgreSQL, Redis, and private CIDRs except explicitly required services) must be enforced in deployed environments as defense in depth.
- **Demo Mode Exception:** `SSRF_ALLOWED_INTERNAL_HOSTS=demo-target` is strictly scoped by exact hostname in local development so PulseGuard can monitor the bundled `demo-target` container without opening arbitrary private IP scanning. Production startup rejects non-empty `SSRF_ALLOWED_INTERNAL_HOSTS`.
