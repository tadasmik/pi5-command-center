"""SSRF guard for custom URL watchers. Blocks local, private, metadata, and CGNAT."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

BLOCKED_HOSTS = {
    "localhost",
    "metadata.google.internal",
    "metadata.internal",
}


class SSRFError(ValueError):
    """Raised when a URL resolves to a blocked destination."""


def cgnat_network() -> ipaddress.IPv4Network:
    base = (100 << 24) | (64 << 16)
    return ipaddress.ip_network((base, 10))


def is_blocked_ip(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv4Address) and addr in cgnat_network():
        return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def resolve_ips(host: str, resolver=socket.getaddrinfo) -> list[str]:
    try:
        infos = resolver(host, None)
    except socket.gaierror as exc:
        raise SSRFError("unresolved host") from exc
    ips = []
    for info in infos:
        if len(info) >= 5 and info[4]:
            ips.append(str(info[4][0]))
    return ips


def assert_public_http_url(url: str, resolver=socket.getaddrinfo) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise SSRFError("unsupported url")
    if parsed.username or parsed.password:
        raise SSRFError("unsupported url")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise SSRFError("blocked host")
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        ips = resolve_ips(host, resolver)
    if not ips or any(is_blocked_ip(ip) for ip in ips):
        raise SSRFError("blocked address")
    return url
