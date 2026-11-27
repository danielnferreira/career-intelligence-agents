"""SSRF protection and compliance guards (LinkedIn exclusion, safe redirects)."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx


class SSRFError(ValueError):
    """Raised when a URL fails SSRF validation (scheme, host, IP, or redirect)."""


class ComplianceError(ValueError):
    """Raised when a source or URL violates compliance rules (e.g. LinkedIn exclusion)."""


# Cloud metadata and loopback hostnames that must always be blocked.
BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata.goog",
        "metadata",
        "instance-data",
        "instance-data.ec2.internal",
    }
)

# Strictly excluded domains for automated discovery searches.
EXCLUDED_AUTOMATED_DOMAINS: frozenset[str] = frozenset(
    {
        "linkedin.com",
        "lnkd.in",
    }
)

# Explicit private / loopback / link-local / metadata / CGNAT / reserved IPv4 & IPv6 networks.
BLOCKED_IP_NETWORKS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT / shared address space
    ipaddress.ip_network("127.0.0.0/8"),  # Loopback
    ipaddress.ip_network("169.254.0.0/16"),  # Link-local + cloud metadata 169.254.169.254
    ipaddress.ip_network("172.16.0.0/12"),  # RFC1918
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),  # RFC1918
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("224.0.0.0/4"),  # Multicast
    ipaddress.ip_network("240.0.0.0/4"),  # Reserved
    ipaddress.ip_network("::1/128"),  # IPv6 loopback
    ipaddress.ip_network("::/128"),  # IPv6 unspecified
    ipaddress.ip_network("fc00::/7"),  # IPv6 ULA
    ipaddress.ip_network("fe80::/10"),  # IPv6 link-local
    ipaddress.ip_network("ff00::/8"),  # IPv6 multicast
)


def is_ip_blocked(ip_str: str) -> bool:
    """Return True if the IP address is private, loopback, link-local, metadata, or reserved."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True

    # Unwrap IPv4-mapped IPv6 addresses such as ::ffff:127.0.0.1 or ::ffff:169.254.169.254
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped

    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return True

    return any(addr in net for net in BLOCKED_IP_NETWORKS)


def is_excluded_domain(
    url: str,
    excluded_domains: frozenset[str] = EXCLUDED_AUTOMATED_DOMAINS,
) -> bool:
    """Return True if the URL's host matches an excluded domain (e.g. linkedin.com)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False
    for domain in excluded_domains:
        d = domain.lower().lstrip(".")
        if host == d or host.endswith(f".{d}"):
            return True
    return False


def enforce_not_excluded_domain(
    url: str,
    excluded_domains: frozenset[str] = EXCLUDED_AUTOMATED_DOMAINS,
) -> None:
    """Raise ComplianceError if the URL belongs to an excluded domain (e.g. LinkedIn)."""
    if is_excluded_domain(url, excluded_domains=excluded_domains):
        raise ComplianceError(f"Automated access to excluded domain is strictly forbidden: {url}")


def _default_dns_resolver(hostname: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and sockaddr[0] not in ips:
            ips.append(str(sockaddr[0]))
    return ips


class SSRFGuard:
    """Validates outbound URLs and redirect hops against SSRF & compliance rules."""

    def __init__(
        self,
        *,
        allowed_schemes: frozenset[str] = frozenset({"https"}),
        allow_http: bool = False,
        allowed_hosts: frozenset[str] | None = None,
        excluded_domains: frozenset[str] = EXCLUDED_AUTOMATED_DOMAINS,
        dns_resolver: Callable[[str, int], list[str]] | None = None,
        max_redirects: int = 5,
    ) -> None:
        schemes = set(allowed_schemes)
        if allow_http:
            schemes.add("http")
        self.allowed_schemes: frozenset[str] = frozenset(schemes)
        self.allowed_hosts = (
            frozenset(h.lower().rstrip(".") for h in allowed_hosts)
            if allowed_hosts is not None
            else None
        )
        self.excluded_domains = excluded_domains
        self._dns_resolver = dns_resolver or _default_dns_resolver
        self.max_redirects = max_redirects

    def validate_url(self, url: str) -> str:
        """Validate a URL for scheme, host, excluded domains, and resolved IP addresses.

        Returns the validated URL string or raises SSRFError / ComplianceError.
        """
        if not url or not isinstance(url, str):
            raise SSRFError("URL must be a non-empty string.")

        parsed = urlparse(url.strip())
        scheme = (parsed.scheme or "").lower()
        if scheme not in self.allowed_schemes:
            raise SSRFError(
                f"Blocked URL scheme '{scheme}'. Allowed: {sorted(self.allowed_schemes)}."
            )

        if parsed.username or parsed.password:
            raise SSRFError("URLs containing embedded credentials are not permitted.")

        hostname = (parsed.hostname or "").lower().rstrip(".")
        if not hostname:
            raise SSRFError("URL must include a valid hostname.")

        if (
            hostname in BLOCKED_HOSTNAMES
            or hostname.endswith(".local")
            or hostname.endswith(".internal")
        ):
            raise SSRFError(f"Blocked internal/metadata hostname: {hostname}")

        enforce_not_excluded_domain(url, excluded_domains=self.excluded_domains)

        if self.allowed_hosts is not None:
            if not any(
                hostname == allowed or hostname.endswith(f".{allowed}")
                for allowed in self.allowed_hosts
            ):
                raise SSRFError(f"Hostname '{hostname}' is not in the allowed host list.")

        # Direct IP literal check first (covers decimal/IPv4/IPv6 literals).
        try:
            ipaddress.ip_address(hostname)
            is_literal = True
        except ValueError:
            is_literal = False

        if is_literal:
            if is_ip_blocked(hostname):
                raise SSRFError(f"Blocked private/loopback/link-local/metadata IP: {hostname}")
            return url.strip()

        port = parsed.port or (443 if scheme == "https" else 80)
        try:
            resolved_ips = self._dns_resolver(hostname, port)
        except Exception as exc:
            raise SSRFError(f"DNS resolution failed for '{hostname}': {exc}") from exc

        if not resolved_ips:
            raise SSRFError(f"DNS resolution returned no IP addresses for '{hostname}'.")

        for ip_str in resolved_ips:
            if is_ip_blocked(ip_str):
                raise SSRFError(f"Hostname '{hostname}' resolved to blocked IP '{ip_str}'.")

        return url.strip()

    @staticmethod
    def _extract_peer_ip(response: httpx.Response) -> str | None:
        """Extract connected peer IP from the underlying network stream if available."""
        stream = response.extensions.get("network_stream") if response.extensions else None
        if stream is None:
            return None
        get_extra = getattr(stream, "get_extra_info", None)
        if not callable(get_extra):
            return None
        peername = get_extra("peername")
        if isinstance(peername, tuple) and peername:
            return str(peername[0])
        return None

    async def safe_get(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 15.0,
        max_bytes: int = 2 * 1024 * 1024,
        allowed_content_types: frozenset[str] | None = None,
        **kwargs: Any,
    ) -> tuple[httpx.Response, list[str]]:
        """Perform an HTTP GET while validating the initial URL, EVERY redirect hop,
        connected peer IP (DNS rebinding TOCTOU defense), content-type, and max response size.

        Returns `(response, redirect_chain)`.
        """
        current_url = self.validate_url(url)
        redirect_chain: list[str] = [current_url]

        for _ in range(self.max_redirects + 1):
            async with client.stream(
                "GET",
                current_url,
                headers=headers,
                timeout=timeout,
                follow_redirects=False,
                **kwargs,
            ) as stream_resp:
                # Defense-in-depth against DNS rebinding (TOCTOU): re-check connected peer IP
                peer_ip = self._extract_peer_ip(stream_resp)
                if peer_ip is not None and is_ip_blocked(peer_ip):
                    raise SSRFError(
                        f"Connected peer IP '{peer_ip}' is blocked by SSRF policy (DNS rebinding guard)."
                    )

                if stream_resp.is_redirect and "location" in stream_resp.headers:
                    if len(redirect_chain) > self.max_redirects:
                        raise SSRFError(
                            f"Exceeded maximum redirects ({self.max_redirects}) for {url}"
                        )
                    next_url = urljoin(current_url, stream_resp.headers["location"])
                    current_url = self.validate_url(next_url)
                    redirect_chain.append(current_url)
                    continue

                if allowed_content_types is not None and stream_resp.status_code == 200:
                    ct_raw = stream_resp.headers.get("content-type", "")
                    mime = ct_raw.split(";", 1)[0].strip().lower()
                    if mime and mime not in allowed_content_types:
                        raise SSRFError(
                            f"Disallowed content-type '{mime}'. Allowed: {sorted(allowed_content_types)}."
                        )

                content_length_hdr = stream_resp.headers.get("content-length")
                if content_length_hdr:
                    try:
                        declared_len = int(content_length_hdr)
                        if declared_len > max_bytes:
                            raise SSRFError(
                                f"Response Content-Length ({declared_len} bytes) exceeds limit ({max_bytes} bytes)."
                            )
                    except ValueError:
                        pass

                chunks = bytearray()
                async for chunk in stream_resp.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > max_bytes:
                        raise SSRFError(
                            f"Streamed response exceeded maximum allowed size ({max_bytes} bytes)."
                        )

                # aiter_bytes() already decodes Content-Encoding; strip it so httpx.Response
                # does not attempt a second decompression pass on the decoded bytes.
                clean_headers = httpx.Headers(
                    [
                        (k, v)
                        for k, v in stream_resp.headers.multi_items()
                        if k.lower() not in {"content-encoding", "content-length"}
                    ]
                )
                buffered = httpx.Response(
                    status_code=stream_resp.status_code,
                    headers=clean_headers,
                    content=bytes(chunks),
                    request=stream_resp.request,
                )
                return buffered, redirect_chain

        raise SSRFError(f"Exceeded maximum redirects ({self.max_redirects}) for {url}")
