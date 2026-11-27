"""Unit tests for SSRFGuard and LinkedIn compliance enforcement."""

from __future__ import annotations

import httpx
import pytest
from discovery.security import (
    ComplianceError,
    SSRFError,
    SSRFGuard,
    enforce_not_excluded_domain,
    is_excluded_domain,
    is_ip_blocked,
)


@pytest.mark.parametrize(
    "ip",
    [
        "169.254.169.254",
        "127.0.0.1",
        "127.255.255.254",
        "10.0.0.1",
        "10.255.0.5",
        "172.16.0.1",
        "172.31.255.255",
        "192.168.0.1",
        "192.168.1.100",
        "0.0.0.0",  # noqa: S104 - negative SSRF fixture; no listening socket.
        "100.64.0.1",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
    ],
)
def test_is_ip_blocked_private_loopback_metadata(ip: str) -> None:
    assert is_ip_blocked(ip) is True


@pytest.mark.parametrize("ip", ["8.8.8.8", "1.1.1.1", "104.18.32.7", "2606:4700:4700::1111"])
def test_is_ip_blocked_allows_public_ips(ip: str) -> None:
    assert is_ip_blocked(ip) is False


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://boards-api.greenhouse.io/jobs",
        "gopher://127.0.0.1:70/",
        "javascript:alert(1)",
        "http://boards-api.greenhouse.io/v1/boards/gitlab/jobs",
        "https://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/admin",
        "https://10.0.0.5/internal",
        "https://172.16.10.2/internal",
        "https://192.168.1.1/router",
        "https://[::1]/secret",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://localhost/api",
        "https://user:pass@boards-api.greenhouse.io/v1/boards/gitlab/jobs",
    ],
)
def test_ssrf_guard_blocks_unsafe_urls(bad_url: str) -> None:
    guard = SSRFGuard(dns_resolver=lambda host, port: ["104.18.32.7"])
    with pytest.raises(SSRFError):
        guard.validate_url(bad_url)


def test_ssrf_guard_blocks_dns_resolving_to_private_ip() -> None:
    guard = SSRFGuard(dns_resolver=lambda host, port: ["10.0.0.42"])
    with pytest.raises(SSRFError, match="resolved to blocked IP"):
        guard.validate_url("https://rebind.example.com/job/123")


def test_ssrf_guard_allows_public_https_url() -> None:
    guard = SSRFGuard(dns_resolver=lambda host, port: ["104.18.32.7"])
    validated = guard.validate_url("https://boards-api.greenhouse.io/v1/boards/gitlab/jobs")
    assert validated == "https://boards-api.greenhouse.io/v1/boards/gitlab/jobs"


@pytest.mark.parametrize(
    "linkedin_url",
    [
        "https://www.linkedin.com/jobs/view/123456789",
        "https://linkedin.com/jobs/search/?keywords=pm",
        "https://br.linkedin.com/jobs/view/987654",
        "https://lnkd.in/dABC123",
    ],
)
def test_linkedin_strictly_excluded(linkedin_url: str) -> None:
    assert is_excluded_domain(linkedin_url) is True
    with pytest.raises(ComplianceError):
        enforce_not_excluded_domain(linkedin_url)

    guard = SSRFGuard(dns_resolver=lambda host, port: ["104.18.32.7"])
    with pytest.raises(ComplianceError):
        guard.validate_url(linkedin_url)


async def test_ssrf_guard_blocks_redirect_to_metadata_ip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "careers.example.com":
            return httpx.Response(
                302,
                headers={"Location": "https://169.254.169.254/latest/meta-data/"},
            )
        return httpx.Response(200, text="should never be reached")

    guard = SSRFGuard(dns_resolver=lambda host, port: ["93.184.216.34"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SSRFError, match="Blocked private/loopback/link-local/metadata IP"):
            await guard.safe_get(client, "https://careers.example.com/jobs/1")


async def test_ssrf_guard_blocks_redirect_to_private_dns_host() -> None:
    def resolver(host: str, port: int) -> list[str]:
        if host == "careers.example.com":
            return ["93.184.216.34"]
        if host == "internal-redirect.example.com":
            return ["192.168.10.20"]
        return ["93.184.216.34"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302,
            headers={"Location": "https://internal-redirect.example.com/secret"},
        )

    guard = SSRFGuard(dns_resolver=resolver)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SSRFError, match="resolved to blocked IP"):
            await guard.safe_get(client, "https://careers.example.com/jobs/1")


async def test_ssrf_guard_enforces_streaming_response_size_cap() -> None:
    oversized_body = b"x" * 2048

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized_body, headers={"content-type": "text/html"})

    guard = SSRFGuard(dns_resolver=lambda host, port: ["93.184.216.34"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SSRFError, match="exceeds limit|exceeded maximum allowed size"):
            await guard.safe_get(client, "https://careers.example.com/jobs/huge", max_bytes=512)


async def test_ssrf_guard_enforces_content_type_allowlist() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"%PDF-1.7 binary", headers={"content-type": "application/pdf"}
        )

    guard = SSRFGuard(dns_resolver=lambda host, port: ["93.184.216.34"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SSRFError, match="Disallowed content-type"):
            await guard.safe_get(
                client,
                "https://careers.example.com/jobs/doc",
                allowed_content_types=frozenset({"text/html", "application/json"}),
            )


async def test_ssrf_guard_blocks_rebinding_connected_peer_ip() -> None:
    class _FakeNetworkStream:
        def get_extra_info(self, name: str):
            if name == "peername":
                return ("169.254.169.254", 443)
            return None

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="metadata secret",
            request=request,
            extensions={"network_stream": _FakeNetworkStream()},
        )

    guard = SSRFGuard(dns_resolver=lambda host, port: ["93.184.216.34"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SSRFError, match="DNS rebinding guard"):
            await guard.safe_get(client, "https://rebind.example.com/jobs/1")


def test_ats_adapters_enforce_allowed_hosts_even_with_custom_guard() -> None:
    from discovery.adapters import (
        GreenhouseAdapter,
        GreenhouseConfig,
        LeverAdapter,
        LeverConfig,
        RemotiveAdapter,
        RemotiveConfig,
    )

    custom_guard = SSRFGuard(dns_resolver=lambda host, port: ["93.184.216.34"])

    gh = GreenhouseAdapter(GreenhouseConfig(board_token="gitlab"), ssrf_guard=custom_guard)  # noqa: S106 - public ATS board identifier, not a password.
    assert gh.ssrf_guard.allowed_hosts == frozenset({"boards-api.greenhouse.io"})
    with pytest.raises(SSRFError, match="not in the allowed host list"):
        gh.ssrf_guard.validate_url("https://evil.example.com/jobs")

    lv = LeverAdapter(LeverConfig(company_slug="spotify"), ssrf_guard=custom_guard)
    assert lv.ssrf_guard.allowed_hosts == frozenset({"api.lever.co"})
    with pytest.raises(SSRFError, match="not in the allowed host list"):
        lv.ssrf_guard.validate_url("https://evil.example.com/jobs")

    rm = RemotiveAdapter(RemotiveConfig(), ssrf_guard=custom_guard)
    assert rm.ssrf_guard.allowed_hosts == frozenset({"remotive.com"})
    with pytest.raises(SSRFError, match="not in the allowed host list"):
        rm.ssrf_guard.validate_url("https://evil.example.com/jobs")
