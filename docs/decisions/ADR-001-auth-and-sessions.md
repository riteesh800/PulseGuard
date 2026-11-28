# ADR-001: Authentication, Sessions, and Token Invalidation

- **Status:** Accepted
- **Date:** 2026-11-28
- **Decision Makers:** PulseGuard Engineering Team

## Context

PulseGuard requires user registration, login, logout, current-user lookup, and strict per-user resource isolation. Tokens must be short-lived, protected against XSS theft where practical, and support immediate invalidation on logout.

## Decision

1. **Password Hashing:** Argon2id via `argon2-cffi` (chosen over legacy bcrypt for memory-hard resistance against GPU cracking and no 72-byte input truncation limit).
2. **Cookie-Based HttpOnly JWT Session + Refresh Rotation:**
   - Upon login or registration, the API issues:
     - Short-lived `access_token` (15 minutes, JWT with unique `jti`, `sub`, `type="access"`), stored in an `HttpOnly`, `SameSite=Lax` (`Secure=true` in production) cookie (`pg_access_token`).
     - Longer-lived `refresh_token` (7 days, JWT with unique `jti`, `sub`, `type="refresh"`), stored in an `HttpOnly`, `SameSite=Lax` (`Secure=true` in production) cookie (`pg_refresh_token`) restricted to `/api/v1/auth`.
   - For API clients / automated tests that pass `Authorization: Bearer <token>`, bearer tokens are also accepted for stateless clients while browsers use `HttpOnly` cookies transparently.
3. **CSRF Defense for Cookie Auth:**
   - State-changing endpoints enforce `SameSite=Lax` cookies plus explicit Origin/Referer checks when cookie auth is used, alongside a `X-CSRF-Token` double-submit header option when enabled.
4. **Logout and Revocation:**
   - A `revoked_tokens` table (plus Redis fast-path cache when available) tracks revoked token `jti` values until expiry.
   - Logging out revokes both the active access `jti` and refresh `jti`, and clears both cookies.
   - Refresh rotation revokes the consumed refresh `jti` and issues a fresh pair.

## Consequences

- Browser sessions never store JWTs in `localStorage`, preventing XSS token exfiltration.
- Logout immediately invalidates tokens rather than waiting for expiration.
- Requires PostgreSQL (`revoked_tokens`) cleanup of expired entries alongside retention cleanup.
