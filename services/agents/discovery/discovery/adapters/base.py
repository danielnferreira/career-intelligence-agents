"""Pluggable JobSourceAdapter base class with SSRF guard, rate limiting, retries, and telemetry."""

from __future__ import annotations

import asyncio
import html
import re
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from ..models import AdapterTelemetry, RawJobPosting, WorkMode
from ..rate_limit import RateLimiter
from ..security import SSRFGuard

_SCRIPT_STYLE_RE = re.compile(
    r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

MAX_ATS_JSON_BYTES = 10 * 1024 * 1024  # 10 MB cap for ATS JSON feeds
ALLOWED_JSON_CONTENT_TYPES: frozenset[str] = frozenset(
    {"application/json", "text/json", "application/problem+json", "text/plain"}
)


def strip_html(raw_html: str) -> str:
    """Convert HTML job description into clean plain text deterministically.

    Strips <script>, <style>, and <noscript> blocks first so JS-only shells
    do not masquerade as substantive job text.
    """
    if not raw_html:
        return ""
    unescaped = html.unescape(raw_html)
    # Second unescape handles double-encoded Greenhouse content payloads
    unescaped = html.unescape(unescaped)
    without_scripts = _SCRIPT_STYLE_RE.sub(" ", unescaped)
    no_tags = _TAG_RE.sub(" ", without_scripts)
    return _WS_RE.sub(" ", no_tags).strip()


def infer_work_mode(*texts: str | None) -> WorkMode:
    """Conservatively infer WorkMode from explicit PT/EN location, title, or description strings."""
    combined = " ".join(t for t in texts if t).lower()
    if not combined:
        return WorkMode.UNKNOWN
    if any(
        tok in combined
        for tok in (
            "hybrid",
            "hibrido",
            "híbrido",
            "semi-presencial",
            "semipresencial",
            "semi presencial",
        )
    ):
        return WorkMode.HYBRID
    if any(
        tok in combined
        for tok in (
            "100% remoto",
            "trabalho remoto",
            "teletrabalho",
            "home office",
            "remote",
            "remoto",
            "anywhere",
            "worldwide",
        )
    ):
        return WorkMode.REMOTE
    if any(
        tok in combined
        for tok in (
            "on-site",
            "onsite",
            "on site",
            "presencial",
            "in-office",
            "in office",
            "escritório",
            "escritorio",
        )
    ):
        return WorkMode.ONSITE
    return WorkMode.UNKNOWN


class AdapterConfig(BaseModel):
    """Base configuration shared by all JobSourceAdapter implementations."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    timeout_seconds: float = Field(default=15.0, gt=0.0, le=60.0)
    max_retries: int = Field(default=2, ge=0, le=5)
    requests_per_second: float = Field(default=2.0, gt=0.0, le=20.0)
    user_agent: str = Field(default="AgentesDeVagas/0.1 (+authorized-public-ats)")


class AdapterFetchError(RuntimeError):
    """Raised when an upstream job source fails after bounded retries."""

    def __init__(self, source_id: str, message: str, http_status: int | None = None) -> None:
        super().__init__(f"[{source_id}] {message}")
        self.source_id = source_id
        self.http_status = http_status


class JobSourceAdapter(ABC):
    """Abstract base class for authorized, ToS-compliant job source adapters."""

    source_id: str
    source_name: str
    required_allowed_hosts: frozenset[str] | None = None

    def __init__(
        self,
        config: AdapterConfig | None = None,
        *,
        ssrf_guard: SSRFGuard | None = None,
        rate_limiter: RateLimiter | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config or AdapterConfig()
        if ssrf_guard is None:
            self.ssrf_guard = SSRFGuard(
                allowed_schemes=frozenset({"https"}),
                allowed_hosts=self.required_allowed_hosts,
            )
        elif self.required_allowed_hosts is not None and ssrf_guard.allowed_hosts is None:
            # Always enforce mandatory ATS host allowlist even when a custom guard is supplied.
            self.ssrf_guard = SSRFGuard(
                allowed_schemes=ssrf_guard.allowed_schemes,
                allowed_hosts=self.required_allowed_hosts,
                excluded_domains=ssrf_guard.excluded_domains,
                dns_resolver=ssrf_guard._dns_resolver,
                max_redirects=ssrf_guard.max_redirects,
            )
        else:
            self.ssrf_guard = ssrf_guard
        self.rate_limiter = rate_limiter or RateLimiter(
            requests_per_second=self.config.requests_per_second
        )
        self._external_client = client

    async def _request_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        telemetry: AdapterTelemetry,
    ) -> Any:
        """Perform an SSRF-validated, rate-limited GET request with bounded retries."""
        headers = {
            "User-Agent": self.config.user_agent,
            "Accept": "application/json",
        }
        own_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient()
        try:
            last_error: Exception | None = None
            for attempt in range(self.config.max_retries + 1):
                await self.rate_limiter.acquire()
                try:
                    response, _chain = await self.ssrf_guard.safe_get(
                        client,
                        url,
                        headers=headers,
                        params=params,
                        timeout=self.config.timeout_seconds,
                        max_bytes=MAX_ATS_JSON_BYTES,
                        allowed_content_types=ALLOWED_JSON_CONTENT_TYPES,
                    )
                    telemetry.http_status = response.status_code

                    if response.status_code == 429:
                        telemetry.rate_limited_count += 1
                        retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
                        if attempt < self.config.max_retries:
                            await asyncio.sleep(min(retry_after, 5.0))
                            continue
                        raise AdapterFetchError(
                            self.source_id,
                            "Rate limited (HTTP 429) after retries.",
                            http_status=429,
                        )

                    if response.status_code >= 500:
                        if attempt < self.config.max_retries:
                            await asyncio.sleep(min(0.5 * (2**attempt), 4.0))
                            continue
                        raise AdapterFetchError(
                            self.source_id,
                            f"Upstream server error HTTP {response.status_code}.",
                            http_status=response.status_code,
                        )

                    if response.status_code >= 400:
                        raise AdapterFetchError(
                            self.source_id,
                            f"Upstream client error HTTP {response.status_code}.",
                            http_status=response.status_code,
                        )

                    return response.json()

                except (AdapterFetchError, ValueError):
                    # ValueError covers SSRFError, ComplianceError, and invalid JSON
                    raise
                except httpx.HTTPError as exc:
                    last_error = exc
                    if attempt < self.config.max_retries:
                        await asyncio.sleep(min(0.5 * (2**attempt), 4.0))
                        continue
                    raise AdapterFetchError(self.source_id, f"Network error: {exc}") from exc

            raise AdapterFetchError(self.source_id, f"Request failed: {last_error}")
        finally:
            if own_client:
                await client.aclose()

    @staticmethod
    def _parse_retry_after(value: str | None) -> float:
        if not value:
            return 1.0
        try:
            return max(0.1, float(value))
        except ValueError:
            return 1.0

    @abstractmethod
    async def fetch_raw(self, telemetry: AdapterTelemetry) -> list[dict[str, Any]]:
        """Fetch raw job records from the authorized source."""

    @abstractmethod
    def normalize(self, raw_item: dict[str, Any]) -> RawJobPosting:
        """Normalize one raw source record into a validated RawJobPosting."""

    async def fetch_and_normalize(self) -> tuple[list[RawJobPosting], AdapterTelemetry]:
        """Execute full fetch -> normalize cycle with structured telemetry."""
        started = datetime.now(UTC)
        t0 = time.monotonic()
        telemetry = AdapterTelemetry(source_id=self.source_id, started_at=started)

        if not self.config.enabled:
            telemetry.completed_at = datetime.now(UTC)
            return [], telemetry

        try:
            raw_items = await self.fetch_raw(telemetry)
            telemetry.fetched_count = len(raw_items)
            normalized: list[RawJobPosting] = []
            for item in raw_items:
                try:
                    normalized.append(self.normalize(item))
                except Exception as exc:
                    telemetry.error_count += 1
                    if telemetry.error_message is None:
                        telemetry.error_message = f"Normalization error: {exc}"
            telemetry.normalized_count = len(normalized)
            return normalized, telemetry
        except Exception as exc:
            telemetry.error_count += 1
            telemetry.error_message = str(exc)
            raise
        finally:
            telemetry.completed_at = datetime.now(UTC)
            telemetry.duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
