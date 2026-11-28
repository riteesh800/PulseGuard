"""Asynchronous SSRF-protected HTTP/HTTPS monitoring probe."""

from __future__ import annotations

import ssl
import time
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.core.config import Settings, get_settings
from app.monitoring.ssrf import SSRFError, build_ssrf_safe_client, validate_target_url


@dataclass(slots=True)
class ProbeResult:
    """Outcome of a single HTTP/HTTPS endpoint check."""

    success: bool
    is_degraded: bool
    status_code: int | None
    response_time_ms: float | None
    response_size_bytes: int | None
    error_category: str | None
    error_detail: str | None


async def execute_http_probe(
    url: str,
    *,
    method: str = "GET",
    timeout_seconds: int = 5,
    expected_status_codes: list[int] | None = None,
    latency_threshold_ms: int | None = None,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ProbeResult:
    """Execute an SSRF-validated HTTP/HTTPS probe with bounded redirects and body reading."""
    cfg = settings or get_settings()
    expected = expected_status_codes or [200]
    start = time.perf_counter()

    client: httpx.AsyncClient
    if transport is not None:
        timeout = httpx.Timeout(float(timeout_seconds))
        client = httpx.AsyncClient(
            transport=transport,
            timeout=timeout,
            follow_redirects=False,
            headers={"User-Agent": "PulseGuard-Monitor/1.0"},
        )
    else:
        client = build_ssrf_safe_client(timeout_seconds=float(timeout_seconds), settings=cfg)

    current_url = url
    redirects_remaining = cfg.max_redirects

    try:
        async with client:
            while True:
                # Re-validate syntax & DNS before every request hop (including redirects).
                validate_target_url(current_url, settings=cfg, resolve_dns=(transport is None))

                async with client.stream(method, current_url) as response:
                    if response.is_redirect and response.headers.get("location"):
                        if redirects_remaining <= 0:
                            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
                            return ProbeResult(
                                success=False,
                                is_degraded=False,
                                status_code=response.status_code,
                                response_time_ms=elapsed_ms,
                                response_size_bytes=0,
                                error_category="too_many_redirects",
                                error_detail=(
                                    f"Exceeded maximum redirects ({cfg.max_redirects})"
                                ),
                            )
                        location = response.headers["location"]
                        current_url = urljoin(current_url, location)
                        redirects_remaining -= 1
                        continue

                    # Read response body safely up to configured byte cap
                    bytes_read = 0
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        bytes_read += len(chunk)
                        if bytes_read >= cfg.max_response_body_bytes:
                            bytes_read = cfg.max_response_body_bytes
                            break

                    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
                    status_code = response.status_code

                    if status_code not in expected:
                        return ProbeResult(
                            success=False,
                            is_degraded=False,
                            status_code=status_code,
                            response_time_ms=elapsed_ms,
                            response_size_bytes=bytes_read,
                            error_category="status_mismatch",
                            error_detail=(
                                f"Received HTTP {status_code}; expected one of {expected}"
                            ),
                        )

                    is_degraded = (
                        latency_threshold_ms is not None
                        and elapsed_ms > float(latency_threshold_ms)
                    )
                    return ProbeResult(
                        success=True,
                        is_degraded=is_degraded,
                        status_code=status_code,
                        response_time_ms=elapsed_ms,
                        response_size_bytes=bytes_read,
                        error_category=None,
                        error_detail=None,
                    )

    except SSRFError as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ProbeResult(
            success=False,
            is_degraded=False,
            status_code=None,
            response_time_ms=elapsed_ms,
            response_size_bytes=None,
            error_category=exc.code,
            error_detail=exc.message,
        )
    except httpx.TimeoutException:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ProbeResult(
            success=False,
            is_degraded=False,
            status_code=None,
            response_time_ms=elapsed_ms,
            response_size_bytes=None,
            error_category="timeout",
            error_detail=f"Request timed out after {timeout_seconds}s",
        )
    except (httpx.ConnectError, httpx.NetworkError) as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        cause = exc.__cause__
        if isinstance(cause, ssl.SSLError) or "SSL" in str(exc) or "TLS" in str(exc):
            return ProbeResult(
                success=False,
                is_degraded=False,
                status_code=None,
                response_time_ms=elapsed_ms,
                response_size_bytes=None,
                error_category="tls_error",
                error_detail="TLS handshake or certificate verification failed",
            )
        return ProbeResult(
            success=False,
            is_degraded=False,
            status_code=None,
            response_time_ms=elapsed_ms,
            response_size_bytes=None,
            error_category="connection_error",
            error_detail="Unable to connect to target endpoint",
        )
    except httpx.HTTPError:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ProbeResult(
            success=False,
            is_degraded=False,
            status_code=None,
            response_time_ms=elapsed_ms,
            response_size_bytes=None,
            error_category="invalid_response",
            error_detail="Target returned an invalid HTTP response",
        )
