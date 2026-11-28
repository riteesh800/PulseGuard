"""SSRF-hardened URL validation, DNS verification, and IP-pinned HTTP transport."""

from __future__ import annotations

import ipaddress
import re
import socket
import typing
from urllib.parse import urlsplit

import httpcore
import httpx
from httpcore._backends.anyio import AnyIOBackend

from app.core.config import Settings, get_settings

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

_METADATA_NETWORKS = (
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fd00:ec2::254/128"),
    ipaddress.ip_network("100.100.100.200/32"),
)

_NON_PUBLIC_EXTRA_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT RFC 6598
    ipaddress.ip_network("198.18.0.0/15"),  # Benchmarking RFC 2544
    ipaddress.ip_network("192.0.0.0/24"),   # IETF protocol assignments
    ipaddress.ip_network("192.0.2.0/24"),   # TEST-NET-1
    ipaddress.ip_network("198.51.100.0/24"),  # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),   # TEST-NET-3
    ipaddress.ip_network("2001:db8::/32"),    # Documentation IPv6
    ipaddress.ip_network("fc00::/7"),         # Unique Local IPv6
)

_OCTAL_OR_HEX_SEGMENT_RE = re.compile(r"^(0[0-7]+|0x[0-9a-fA-F]+)$")


class SSRFError(Exception):
    """Raised when a URL fails syntactic, DNS, or IP SSRF policy checks."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _has_obscured_ip_host(hostname: str) -> bool:
    """Reject integer, octal, or hexadecimal IPv4 notations (e.g. 2130706433, 0177.0.0.1)."""
    if hostname.isdigit():
        return True
    hex_chars = "0123456789abcdefABCDEF"
    if hostname.lower().startswith("0x") and all(c in hex_chars for c in hostname[2:]):
        return True
    parts = hostname.split(".")
    if len(parts) <= 4 and all(
        _OCTAL_OR_HEX_SEGMENT_RE.match(p) or p.isdigit() for p in parts if p
    ):
        # Allow normal numeric hostnames only if standard decimal IPv4 (checked later)
        if any(_OCTAL_OR_HEX_SEGMENT_RE.match(p) for p in parts):
            return True
        if len(parts) < 4:
            return True
    return False


def validate_url_syntax(raw_url: str, settings: Settings | None = None) -> tuple[str, str, int]:
    """Validate URL scheme, characters, credentials, hostname, and allowed port.

    Returns ``(normalized_scheme, hostname, port)``.
    """
    cfg = settings or get_settings()
    if not raw_url or not isinstance(raw_url, str):
        raise SSRFError("invalid_url", "URL is required")

    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_url):
        raise SSRFError("invalid_url", "URL contains invalid control characters")
    if any(ch.isspace() for ch in raw_url):
        raise SSRFError("invalid_url", "URL cannot contain whitespace")
    if "\\" in raw_url:
        raise SSRFError("invalid_url", "URL cannot contain backslashes")

    try:
        parsed = urlsplit(raw_url)
    except ValueError as exc:
        raise SSRFError("invalid_url", "Malformed URL") from exc

    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SSRFError("invalid_url", "Only http and https URLs are permitted")

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SSRFError("invalid_url", "Embedded credentials in URLs are forbidden")

    hostname = parsed.hostname
    if not hostname:
        raise SSRFError("invalid_url", "URL must contain a valid hostname")

    if "%" in hostname:
        raise SSRFError("invalid_url", "Percent-encoded hostnames or IPv6 zone IDs are forbidden")

    if _has_obscured_ip_host(hostname):
        raise SSRFError("ssrf_blocked", "Obscured numeric/octal/hex IP notation is blocked")

    try:
        port = parsed.port
    except ValueError as exc:
        raise SSRFError("invalid_url", "Invalid port in URL") from exc

    resolved_port = port if port is not None else (443 if scheme == "https" else 80)
    if resolved_port not in cfg.allowed_monitor_ports:
        allowed = ", ".join(str(p) for p in cfg.allowed_monitor_ports)
        raise SSRFError(
            "invalid_url",
            f"Port {resolved_port} is not permitted. Allowed ports: {allowed}",
        )

    return scheme, hostname.lower(), resolved_port


def _extract_embedded_ips(ip: IPAddress) -> list[IPAddress]:
    """Return the IP itself plus any embedded IPv4 addresses (mapped, 6to4, Teredo)."""
    ips: list[IPAddress] = [ip]
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ips.append(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            ips.append(ip.sixtofour)
        if ip.teredo is not None:
            ips.extend(ip.teredo)
    return ips


def check_ip_allowed(ip_str: str, hostname: str, settings: Settings | None = None) -> str:
    """Validate a resolved IP address against SSRF rules and return canonical IP string."""
    cfg = settings or get_settings()
    if "%" in ip_str:
        raise SSRFError("ssrf_blocked", "Scoped IPv6 zone identifiers are blocked")

    try:
        parsed_ip = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise SSRFError("ssrf_blocked", "Resolved address is not a valid IP") from exc

    allowlisted_dev_host = (
        cfg.app_env != "production"
        and hostname.lower() in {h.lower() for h in cfg.ssrf_allowed_internal_hosts}
    )
    allow_private = cfg.app_env != "production" and cfg.ssrf_allow_private_networks

    for candidate in _extract_embedded_ips(parsed_ip):
        # Cloud metadata, multicast, and unspecified addresses are NEVER permitted.
        if any(candidate in net for net in _METADATA_NETWORKS):
            raise SSRFError("ssrf_blocked", "Access to link-local or metadata IPs is blocked")
        if candidate.is_multicast or candidate.is_unspecified:
            raise SSRFError("ssrf_blocked", "Access to multicast or unspecified IPs is blocked")

        if allowlisted_dev_host or allow_private:
            continue

        if (
            candidate.is_private
            or candidate.is_loopback
            or candidate.is_link_local
            or candidate.is_reserved
            or not candidate.is_global
            or any(candidate in net for net in _NON_PUBLIC_EXTRA_NETWORKS)
        ):
            raise SSRFError(
                "ssrf_blocked",
                "Destination resolves to a non-public or restricted IP range",
            )

    return str(parsed_ip)


def resolve_and_validate_host(
    hostname: str, port: int, settings: Settings | None = None
) -> list[str]:
    """Resolve DNS records for hostname and validate every returned IP address."""
    cfg = settings or get_settings()

    # Check literal IP directly without DNS lookup
    try:
        ipaddress.ip_address(hostname)
        return [check_ip_allowed(hostname, hostname, cfg)]
    except ValueError:
        pass

    try:
        addrinfo = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SSRFError("dns_error", f"DNS resolution failed for host '{hostname}'") from exc
    except OSError as exc:
        raise SSRFError("dns_error", f"DNS lookup error for host '{hostname}'") from exc

    validated_ips: list[str] = []
    for _family, _socktype, _proto, _canonname, sockaddr in addrinfo:
        raw_ip = str(sockaddr[0])
        normalized_ip = check_ip_allowed(raw_ip, hostname, cfg)
        if normalized_ip not in validated_ips:
            validated_ips.append(normalized_ip)

    if not validated_ips:
        raise SSRFError("dns_error", f"No usable addresses resolved for host '{hostname}'")

    return validated_ips


def validate_target_url(
    raw_url: str,
    settings: Settings | None = None,
    *,
    resolve_dns: bool = True,
) -> list[str]:
    """Full syntactic + optional DNS/IP validation for user-supplied target or webhook URLs."""
    cfg = settings or get_settings()
    _scheme, hostname, port = validate_url_syntax(raw_url, cfg)
    if not resolve_dns:
        # Still reject literal private/loopback IPs at API creation time
        try:
            ipaddress.ip_address(hostname)
            return [check_ip_allowed(hostname, hostname, cfg)]
        except ValueError:
            if hostname in {"localhost", "localhost.localdomain"} and (
                cfg.app_env == "production"
                or hostname not in {h.lower() for h in cfg.ssrf_allowed_internal_hosts}
            ):
                raise SSRFError("ssrf_blocked", "Localhost endpoints are blocked") from None
            return []
    return resolve_and_validate_host(hostname, port, cfg)


class SSRFProtectedNetworkBackend(httpcore.AsyncNetworkBackend):
    """httpcore network backend that resolves DNS, checks SSRF rules, and pins IP on connect."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._inner = AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109
        local_address: str | None = None,
        socket_options: typing.Iterable[httpcore._backends.base.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        # Resolve and validate at connection time, then connect directly to the validated IP
        # so a DNS rebinding response cannot redirect TCP to an internal address.
        validated_ips = resolve_and_validate_host(host, port, self._settings)
        return await self._inner.connect_tcp(
            host=validated_ips[0],
            port=port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,  # noqa: ASYNC109
        socket_options: typing.Iterable[httpcore._backends.base.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        raise SSRFError("ssrf_blocked", "Unix domain socket connections are forbidden")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _SSRFSafeAsyncTransport(httpx.AsyncHTTPTransport):
    """AsyncHTTPTransport wired to SSRFProtectedNetworkBackend."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(retries=0)
        backend = SSRFProtectedNetworkBackend(settings=settings)
        self._pool = httpcore.AsyncConnectionPool(
            network_backend=backend,
            max_connections=20,
            max_keepalive_connections=0,
        )


def build_ssrf_safe_client(
    timeout_seconds: float,
    settings: Settings | None = None,
) -> httpx.AsyncClient:
    """Create an httpx.AsyncClient backed by SSRFProtectedNetworkBackend with redirects off."""
    cfg = settings or get_settings()
    timeout = httpx.Timeout(
        connect=min(timeout_seconds, 5.0),
        read=timeout_seconds,
        write=timeout_seconds,
        pool=timeout_seconds,
    )
    return httpx.AsyncClient(
        transport=_SSRFSafeAsyncTransport(settings=cfg),
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": "PulseGuard-Monitor/1.0"},
    )
