"""Security tests for SSRF protection, DNS rebinding pinning, redirects, and probe limits."""

from __future__ import annotations

import socket

import httpx
import pytest

from app.core.config import Settings
from app.monitoring.probe import execute_http_probe
from app.monitoring.ssrf import (
    SSRFError,
    SSRFProtectedNetworkBackend,
    resolve_and_validate_host,
    validate_target_url,
)


@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://example.com/resource",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://user:pass@example.com/",
        "https://example.com\\@127.0.0.1/",
        "http://127.0.0.1/",
        "http://127.0.0.1:80/",
        "http://localhost/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/",
        "http://10.0.0.5/",
        "http://172.16.0.10/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[fe80::1]/",
        "http://[fd00:ec2::254]/",
        "http://100.64.0.1/",
        "http://224.0.0.1/",
        "http://0.0.0.0/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "https://example.com:6379/",
        "https://example.com:22/",
    ],
)
def test_ssrf_blocks_unsafe_urls_and_encodings(bad_url: str) -> None:
    settings = Settings(app_env="test", ssrf_allowed_internal_hosts=["demo-target"])
    with pytest.raises(SSRFError):
        validate_target_url(bad_url, settings=settings, resolve_dns=False)


def test_ssrf_handles_dns_resolution_failure(mock_public_dns: None) -> None:
    settings = Settings(app_env="test")
    with pytest.raises(SSRFError) as exc_info:
        validate_target_url(
            "https://nonexistent.invalid/health", settings=settings, resolve_dns=True
        )
    assert exc_info.value.code == "dns_error"


def test_ssrf_allows_demo_target_in_dev_but_still_blocks_metadata(
    mock_public_dns: None,
) -> None:
    dev_settings = Settings(
        app_env="development",
        ssrf_allowed_internal_hosts=["demo-target"],
        allowed_monitor_ports=[80, 443, 8090],
    )
    ips = validate_target_url(
        "http://demo-target:8090/health", settings=dev_settings, resolve_dns=True
    )
    assert ips == ["172.20.0.10"]

    with pytest.raises(SSRFError):
        validate_target_url("http://169.254.169.254/latest/meta-data/", settings=dev_settings)


def test_ssrf_rejects_domain_resolving_to_private_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    def _evil_dns(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.10.0.5", 80))]

    monkeypatch.setattr(socket, "getaddrinfo", _evil_dns)
    settings = Settings(app_env="test")
    with pytest.raises(SSRFError) as exc_info:
        resolve_and_validate_host("rebind.attacker.test", 80, settings)
    assert exc_info.value.code == "ssrf_blocked"


@pytest.mark.asyncio
async def test_ssrf_network_backend_pins_resolved_ip_against_dns_rebinding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify connect_tcp connects to the validated IP directly rather than re-resolving."""
    calls = {"count": 0}
    connected_hosts: list[str] = []

    def _rebinding_dns(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        calls["count"] += 1
        ip = "93.184.216.34" if calls["count"] == 1 else "127.0.0.1"
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", _rebinding_dns)

    class _FakeStream:
        pass

    backend = SSRFProtectedNetworkBackend(settings=Settings(app_env="test"))

    async def _fake_connect_tcp(
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109
        local_address: str | None = None,
        socket_options: object = None,
    ) -> object:
        connected_hosts.append(host)
        return _FakeStream()

    monkeypatch.setattr(backend._inner, "connect_tcp", _fake_connect_tcp)

    await backend.connect_tcp("example.com", 443)
    assert connected_hosts == ["93.184.216.34"]

    # On a subsequent connection where DNS rebound to 127.0.0.1, connect_tcp blocks it!
    with pytest.raises(SSRFError) as exc_info:
        await backend.connect_tcp("example.com", 443)
    assert exc_info.value.code == "ssrf_blocked"


@pytest.mark.asyncio
async def test_probe_blocks_redirect_to_private_ip_and_caps_response_size() -> None:
    settings = Settings(app_env="test", max_redirects=2, max_response_body_bytes=128)

    def _redirect_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=302,
            headers={"Location": "http://169.254.169.254/latest/meta-data/"},
        )

    res = await execute_http_probe(
        "https://example.com/start",
        settings=settings,
        transport=httpx.MockTransport(_redirect_handler),
    )
    assert res.success is False
    assert res.error_category == "ssrf_blocked"

    def _huge_body_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=200, content=b"A" * 5000)

    ok_res = await execute_http_probe(
        "https://example.com/large",
        settings=settings,
        transport=httpx.MockTransport(_huge_body_handler),
    )
    assert ok_res.success is True
    assert ok_res.response_size_bytes == 128
