# ADR-003: SSRF Mitigation via Validated IP Pinning in Custom Network Backend

- **Status:** Accepted
- **Date:** 2026-11-28
- **Decision Makers:** PulseGuard Engineering Team

## Context

Because PulseGuard fetches user-supplied URLs for HTTP monitoring, Slack/Discord webhook delivery, and remediation webhooks, Server-Side Request Forgery (SSRF) is the highest-severity application threat.

Validating DNS before calling a standard HTTP client (`httpx.AsyncClient`) still leaves a Time-of-Check to Time-of-Use (TOCTOU) window for **DNS rebinding**: a malicious authoritative DNS server can return a public IP during pre-validation (TTL 0) and `127.0.0.1` or `169.254.169.254` moments later when `httpx` performs its own DNS resolution inside `connect_tcp`.

## Decision

Implement a dedicated SSRF module (`app/monitoring/ssrf.py`) that provides:

1. **Strict URL Parsing & Canonicalization:**
   - Allow only `http` and `https` schemes.
   - Reject embedded credentials (`user:pass@host`), backslashes, whitespace, control characters, empty hostnames, and non-allowlisted ports (default `80, 443`, plus `8090` in demo allowlist mode).
2. **Comprehensive IP Policy (`ipaddress`):**
   - Normalize IPv4-mapped IPv6 addresses (`::ffff:127.0.0.1` -> `127.0.0.1`).
   - Block loopback (`127.0.0.0/8`, `::1/128`), RFC1918 private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), link-local & cloud metadata (`169.254.0.0/16`, `fe80::/10`), CGNAT (`100.64.0.0/10`), unique local IPv6 (`fc00::/7`), multicast, reserved, unspecified (`0.0.0.0/8`, `::`), and benchmarking ranges.
   - Cloud metadata ranges (`169.254.169.254`, `fd00:ec2::254`) are unconditionally blocked even if a development allowlist is configured.
3. **TOCTOU Prevention via `httpcore` Network Backend IP Pinning:**
   - Subclass `httpcore.AsyncNetworkBackend` (`SSRFProtectedNetworkBackend`) so that `connect_tcp(host, port, ...)` performs DNS resolution once, validates every resolved IP address, selects the first valid IP, and connects directly to that validated IP address over TCP while preserving `Host` headers and TLS SNI (`sni_hostname`).
4. **Redirect Re-validation:**
   - Disable automatic redirects (`follow_redirects=False`) and manually validate each `Location` target (up to `MAX_REDIRECTS=3`) through the exact same URL + IP pinning pipeline.
5. **Bounded Streaming:**
   - Read response bodies via streaming up to `MAX_RESPONSE_BODY_BYTES` (default 64 KiB) to prevent memory exhaustion.

## Consequences

- Eliminates DNS rebinding TOCTOU attacks at the Python HTTP client layer.
- Protects not only monitor probes, but also notification webhooks and remediation webhooks.
- Network-level Kubernetes `NetworkPolicy` egress restrictions remain necessary as defense in depth (documented in `docs/SECURITY_THREAT_MODEL.md`).
