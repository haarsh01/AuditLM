"""SSRF/allowlist protection for service-mode target URLs (ADR 0013 §7 — the headline risk of
server-side execution). Every target URL a triggered run will contact is treated as hostile input,
exactly like the blueprint's threat model requires.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

ALLOWED_SCHEMES = frozenset({"http", "https"})

# Hostnames that resolve to cloud metadata services — blocked by name too, defense in depth
# alongside the IP-range check below (which is what actually catches 169.254.169.254 itself, via
# is_link_local on the resolved address).
_BLOCKED_HOSTNAMES = frozenset({"metadata.google.internal"})


class SsrfValidationError(ValueError):
    """Raised when a target URL fails SSRF/allowlist validation."""


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_target_url(url: str) -> None:
    """Raise ``SsrfValidationError`` if ``url`` is not a safe HTTP(S) target.

    Resolves the hostname and rejects the URL if its scheme isn't http/https, its hostname is
    empty, or *any* resolved address is private/loopback/link-local/multicast/reserved/
    unspecified — covers 10/8, 172.16/12, 192.168/16, 127/8, 169.254/16 (includes the cloud
    metadata IP 169.254.169.254), ::1, fc00::/7 (unique local), fe80::/10, and the rest.

    Called both when a run is requested (fast feedback) and again immediately before the worker
    actually issues the request (defense in depth) — this narrows, but per ADR 0013's documented
    residual limitation does not eliminate, a DNS-rebinding time-of-check/time-of-use gap between
    the two checks. `HTTPTarget` itself never follows redirects (httpx's default), so a redirect to
    a blocked address is never actually fetched either way.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise SsrfValidationError(f"target URL scheme must be http or https, got {parsed.scheme!r}")
    hostname = parsed.hostname
    if not hostname:
        raise SsrfValidationError("target URL has no hostname")
    if hostname.lower() in _BLOCKED_HOSTNAMES:
        raise SsrfValidationError(f"target hostname {hostname!r} is blocked")

    try:
        addr_infos = socket.getaddrinfo(hostname, None)
    except OSError as exc:
        raise SsrfValidationError(f"could not resolve target hostname {hostname!r}: {exc}") from exc

    if not addr_infos:
        raise SsrfValidationError(f"target hostname {hostname!r} did not resolve to any address")

    for _family, _type, _proto, _canonname, sockaddr in addr_infos:
        raw_ip = sockaddr[0]
        ip = ipaddress.ip_address(raw_ip)
        if _is_blocked_ip(ip):
            raise SsrfValidationError(
                f"target hostname {hostname!r} resolves to a disallowed address ({raw_ip})"
            )


__all__ = ["SsrfValidationError", "validate_target_url", "ALLOWED_SCHEMES"]
