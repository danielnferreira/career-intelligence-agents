"""Active-status VerificationEngine (Master Prompt Section 18.3).

Invariants & Compliance Policy:
- Intended for authorized ATS public APIs and public job-posting URLs only.
- Rate-limited conservatively per host (default 1 req/sec) and bounded by a 2 MB HTML
  streaming size cap (10 MB for JSON) with strict content-type allowlisting.
- Every outbound URL, redirect hop, and connected peer IP is validated by SSRFGuard.
- HTTP 200 alone is NEVER sufficient to classify a job as ACTIVE.
- JS-rendered empty shells (< 40 visible text chars after stripping scripts/styles)
  classify as UNKNOWN, never ACTIVE.
- Closed/expired/filled markers in PT & EN are inspected in title/headline/leading window
  and record the exact `matched_snippet`.
- Auth walls, CAPTCHAs, bot challenges, 403/429/5xx, and timeouts classify as UNKNOWN
  (never bypassed, never falsely marked ACTIVE).
- Always records `verified_at` in UTC; never invents salary or posted_at.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

import httpx

from .adapters.base import strip_html
from .models import RawJobPosting, VerificationResult, VerificationStatus
from .rate_limit import RateLimiter
from .security import ComplianceError, SSRFError, SSRFGuard

MAX_VERIFICATION_HTML_BYTES = 2 * 1024 * 1024  # 2 MB cap for HTML verification
ALLOWED_VERIFICATION_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "text/html",
        "application/xhtml+xml",
        "application/json",
        "text/json",
        "text/plain",
    }
)
MIN_VISIBLE_CONTENT_CHARS = 40
CLOSED_MARKER_SCAN_WINDOW = 2500
_TITLE_HEADING_RE = re.compile(r"<(title|h1|h2)\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)

# Normalized (accent-folded, lowercase) closed/expired/filled job markers in PT & EN.
CLOSED_JOB_MARKERS: tuple[str, ...] = (
    # Portuguese
    "vaga encerrada",
    "posicao preenchida",
    "vaga preenchida",
    "vaga expirada",
    "esta vaga nao esta mais disponivel",
    "vaga nao esta mais disponivel",
    "vaga nao encontrada",
    "inscricoes encerradas",
    "processo seletivo encerrado",
    "candidaturas encerradas",
    "nao estamos mais aceitando candidaturas",
    "oportunidade encerrada",
    "esta oportunidade foi encerrada",
    # English
    "no longer accepting applications",
    "not accepting applications",
    "job not found",
    "position has been filled",
    "position is filled",
    "role has been filled",
    "this job has expired",
    "job has expired",
    "job is closed",
    "posting has closed",
    "this posting is no longer active",
    "job is no longer available",
    "no longer available",
    "applications are closed",
    "we couldn't find that job",
    "the job you requested could not be found",
    "this job opening has closed",
)

# Markers indicating anti-bot / CAPTCHA / login walls (never bypass; classify as UNKNOWN).
UNVERIFIABLE_WALL_MARKERS: tuple[str, ...] = (
    "verify you are human",
    "just a moment...",
    "attention required! | cloudflare",
    "enable javascript and cookies to continue",
    "complete the captcha",
    "please solve the captcha",
    "sign in to view this job",
    "faca login para visualizar esta vaga",
)


def _fold_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only.lower()).strip()


def _extract_snippet(text: str, marker: str, radius: int = 60) -> str:
    idx = text.find(marker)
    if idx < 0:
        return marker
    start = max(0, idx - radius)
    end = min(len(text), idx + len(marker) + radius)
    return text[start:end].strip()


def _extract_priority_window(body: str, visible_text: str, is_json: bool) -> str:
    """Build the prioritized inspection window: title/h1/h2 + leading text.

    Avoids false CLOSED classifications when a long job description mentions
    phrases like 'applications are closed' in a distant footer/FAQ section.
    """
    if is_json:
        return visible_text[:CLOSED_MARKER_SCAN_WINDOW]
    headings = [strip_html(m.group(2)) for m in _TITLE_HEADING_RE.finditer(body)]
    header_text = " ".join(h for h in headings if h)
    leading = visible_text[:CLOSED_MARKER_SCAN_WINDOW]
    return f"{header_text} {leading}".strip()


def classify_content(
    *,
    http_status: int,
    body: str,
    content_type: str = "",
) -> tuple[VerificationStatus, str, str | None, str | None]:
    """Deterministically classify a response as ACTIVE, CLOSED, or UNKNOWN.

    Returns `(status, reason, matched_marker, matched_snippet)`.
    """
    if http_status in (404, 410):
        return (
            VerificationStatus.CLOSED,
            f"HTTP {http_status} indicates posting removed/closed",
            None,
            None,
        )

    if http_status in (401, 403, 429) or http_status >= 500:
        return (
            VerificationStatus.UNKNOWN,
            f"HTTP {http_status} prevents reliable verification",
            None,
            None,
        )

    if http_status != 200:
        return (
            VerificationStatus.UNKNOWN,
            f"Unexpected HTTP {http_status}; cannot confirm active status",
            None,
            None,
        )

    is_json = "json" in content_type.lower()
    visible_text = body if is_json else strip_html(body)
    folded = _fold_text(visible_text)

    if len(folded) < MIN_VISIBLE_CONTENT_CHARS:
        return (
            VerificationStatus.UNKNOWN,
            "HTTP 200 returned empty, JS-shell, or insufficient visible content to verify active status",
            None,
            None,
        )

    priority_folded = _fold_text(_extract_priority_window(body, visible_text, is_json))

    for marker in CLOSED_JOB_MARKERS:
        if marker in priority_folded:
            snippet = _extract_snippet(priority_folded, marker)
            return (
                VerificationStatus.CLOSED,
                f"Detected closed-job marker in HTTP 200 content: '{marker}'",
                marker,
                snippet,
            )

    for wall in UNVERIFIABLE_WALL_MARKERS:
        if wall in priority_folded:
            snippet = _extract_snippet(priority_folded, wall)
            return (
                VerificationStatus.UNKNOWN,
                f"Blocked by auth/CAPTCHA/bot wall ('{wall}'); never bypassed",
                wall,
                snippet,
            )

    return (
        VerificationStatus.ACTIVE,
        "HTTP 200 with substantive job content and no closed/expired markers",
        None,
        None,
    )


class VerificationEngine:
    """Verifies whether a job posting URL is ACTIVE, CLOSED, or UNKNOWN."""

    def __init__(
        self,
        *,
        ssrf_guard: SSRFGuard | None = None,
        rate_limiter: RateLimiter | None = None,
        timeout_seconds: float = 15.0,
        max_bytes: int = MAX_VERIFICATION_HTML_BYTES,
        user_agent: str = "AgentesDeVagas/0.1 (+job-status-verifier)",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.ssrf_guard = ssrf_guard or SSRFGuard(allowed_schemes=frozenset({"https"}))
        self.rate_limiter = rate_limiter or RateLimiter(requests_per_second=1.0)
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self.user_agent = user_agent
        self._external_client = client

    async def verify_url(self, url: str) -> VerificationResult:
        """Fetch and inspect a job posting URL safely using SSRFGuard."""
        now = datetime.now(UTC)
        if url.startswith("manual://"):
            return VerificationResult(
                url=url,
                final_url=url,
                status=VerificationStatus.UNKNOWN,
                http_status=None,
                reason="Manual import without external URL cannot be verified online",
                verified_at=now,
            )

        own_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient()
        try:
            await self.rate_limiter.acquire()
            response, redirect_chain = await self.ssrf_guard.safe_get(
                client,
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                },
                timeout=self.timeout_seconds,
                max_bytes=self.max_bytes,
                allowed_content_types=ALLOWED_VERIFICATION_CONTENT_TYPES,
            )
            status, reason, marker, snippet = classify_content(
                http_status=response.status_code,
                body=response.text,
                content_type=response.headers.get("content-type", ""),
            )
            return VerificationResult(
                url=url,
                final_url=redirect_chain[-1] if redirect_chain else url,
                status=status,
                http_status=response.status_code,
                reason=reason,
                matched_marker=marker,
                matched_snippet=snippet,
                redirect_chain=redirect_chain,
                verified_at=datetime.now(UTC),
            )
        except (SSRFError, ComplianceError) as exc:
            return VerificationResult(
                url=url,
                final_url=None,
                status=VerificationStatus.UNKNOWN,
                http_status=None,
                reason=f"Blocked by security/compliance guard: {exc}",
                verified_at=datetime.now(UTC),
            )
        except httpx.HTTPError as exc:
            return VerificationResult(
                url=url,
                final_url=None,
                status=VerificationStatus.UNKNOWN,
                http_status=None,
                reason=f"Network/timeout error during verification: {exc}",
                verified_at=datetime.now(UTC),
            )
        finally:
            if own_client:
                await client.aclose()

    async def verify_job(self, job: RawJobPosting) -> tuple[RawJobPosting, VerificationResult]:
        """Verify a RawJobPosting and return an updated copy + VerificationResult.

        Never invents or mutates salary (`compensation`) or `posted_at`.
        """
        result = await self.verify_url(job.url)
        updated = job.model_copy(
            update={
                "verification_status": result.status,
                "verified_at": result.verified_at,
            }
        )
        return updated, result
