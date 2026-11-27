"""Remotive Public Remote Jobs API adapter.

Official endpoint:
  https://remotive.com/api/remote-jobs

Terms compliance (verified from live 0-legal-notice):
- Always links back to the official Remotive listing URL (`url`).
- Always sets `source_attribution = "Remotive"`.
- Uses conservative rate limiting (Remotive advises <= 4 requests/day in production).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import Field

from ..deduplication import canonicalize_url, compute_content_hash
from ..models import AdapterTelemetry, CompensationInfo, RawJobPosting, WorkMode
from ..rate_limit import RateLimiter
from ..security import SSRFGuard
from .base import AdapterConfig, JobSourceAdapter, strip_html


class RemotiveConfig(AdapterConfig):
    search: str | None = None
    category: str | None = None
    limit: int | None = Field(default=25, ge=1, le=200)
    requests_per_second: float = Field(default=0.25, gt=0.0, le=2.0)


class RemotiveAdapter(JobSourceAdapter):
    """Authorized public Remotive API adapter."""

    source_id = "remotive"
    source_name = "Remotive Public API"
    endpoint_url = "https://remotive.com/api/remote-jobs"
    required_allowed_hosts = frozenset({"remotive.com"})

    def __init__(
        self,
        config: RemotiveConfig | None = None,
        *,
        ssrf_guard: SSRFGuard | None = None,
        rate_limiter: RateLimiter | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        cfg = config or RemotiveConfig()
        super().__init__(
            config=cfg,
            ssrf_guard=ssrf_guard,
            rate_limiter=rate_limiter,
            client=client,
        )
        self.remotive_config = cfg

    async def fetch_raw(self, telemetry: AdapterTelemetry) -> list[dict[str, Any]]:
        params: dict[str, Any] = {}
        if self.remotive_config.search:
            params["search"] = self.remotive_config.search
        if self.remotive_config.category:
            params["category"] = self.remotive_config.category
        if self.remotive_config.limit is not None:
            params["limit"] = self.remotive_config.limit

        payload = await self._request_json(
            self.endpoint_url, params=params or None, telemetry=telemetry
        )
        jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        return [j for j in jobs if isinstance(j, dict)]

    def normalize(self, raw_item: dict[str, Any]) -> RawJobPosting:
        external_id = str(raw_item["id"])
        title = str(raw_item.get("title") or "").strip()
        company = str(raw_item.get("company_name") or "").strip()
        location = str(raw_item.get("candidate_required_location") or "Worldwide").strip()
        url = str(raw_item.get("url") or "").strip()
        raw_html = str(raw_item.get("description") or "")
        desc_text = strip_html(raw_html)

        salary_raw = str(raw_item.get("salary") or "").strip()
        compensation = CompensationInfo(raw_text=salary_raw) if salary_raw else None

        posted_at = self._parse_iso_datetime(raw_item.get("publication_date"))
        tags = [str(t).strip() for t in raw_item.get("tags") or [] if str(t).strip()]
        category = str(raw_item.get("category") or "").strip()

        return RawJobPosting(
            source_id=self.source_id,
            external_id=external_id,
            title=title,
            company=company,
            location=location,
            work_mode=WorkMode.REMOTE,
            url=url,
            canonical_url=canonicalize_url(url),
            apply_url=url,
            description_raw=raw_html,
            description_text=desc_text,
            departments=[category] if category else [],
            tags=tags,
            posted_at=posted_at,
            compensation=compensation,
            missing_compensation=compensation is None,
            content_hash=compute_content_hash(desc_text, title=title, company=company),
            source_attribution="Remotive",
            merged_sources=[self.source_id],
            metadata={"job_type": raw_item.get("job_type")},
        )

    @staticmethod
    def _parse_iso_datetime(value: Any) -> datetime | None:
        if not value or not isinstance(value, str):
            return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
