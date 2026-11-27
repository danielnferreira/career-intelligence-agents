"""Jobicy Public Remote Jobs API v2 adapter.

Official endpoint:
  https://jobicy.com/api/v2/remote-jobs?count=50&geo=brazil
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


class JobicyConfig(AdapterConfig):
    geo: str | None = Field(default="brazil")
    count: int = Field(default=50, ge=1, le=100)
    industry: str | None = None
    tag: str | None = None
    requests_per_second: float = Field(default=0.5, gt=0.0, le=2.0)


class JobicyAdapter(JobSourceAdapter):
    """Authorized public Jobicy v2 API adapter."""

    source_name = "Jobicy Public API v2"
    endpoint_url = "https://jobicy.com/api/v2/remote-jobs"
    required_allowed_hosts = frozenset({"jobicy.com"})

    def __init__(
        self,
        config: JobicyConfig | None = None,
        *,
        ssrf_guard: SSRFGuard | None = None,
        rate_limiter: RateLimiter | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        cfg = config or JobicyConfig()
        self.source_id = f"jobicy:{cfg.geo}" if cfg.geo else "jobicy"
        super().__init__(
            config=cfg,
            ssrf_guard=ssrf_guard,
            rate_limiter=rate_limiter,
            client=client,
        )
        self.jobicy_config = cfg

    async def fetch_raw(self, telemetry: AdapterTelemetry) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"count": self.jobicy_config.count}
        if self.jobicy_config.geo:
            params["geo"] = self.jobicy_config.geo
        if self.jobicy_config.industry:
            params["industry"] = self.jobicy_config.industry
        if self.jobicy_config.tag:
            params["tag"] = self.jobicy_config.tag

        payload = await self._request_json(self.endpoint_url, params=params, telemetry=telemetry)
        jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        return [j for j in jobs if isinstance(j, dict)]

    def normalize(self, raw_item: dict[str, Any]) -> RawJobPosting:
        external_id = str(raw_item["id"])
        title = strip_html(str(raw_item.get("jobTitle") or "")).strip()
        company = strip_html(str(raw_item.get("companyName") or "")).strip()
        location = strip_html(str(raw_item.get("jobGeo") or "Brazil")).strip() or "Brazil"
        url = str(raw_item.get("url") or "").strip()
        raw_html = str(raw_item.get("jobDescription") or raw_item.get("jobExcerpt") or "")
        desc_text = strip_html(raw_html)

        min_sal = self._parse_float(raw_item.get("annualSalaryMin"))
        max_sal = self._parse_float(raw_item.get("annualSalaryMax"))
        currency = str(raw_item.get("salaryCurrency") or "").strip().upper() or None
        raw_salary_parts = [
            f"{int(v) if v.is_integer() else v}" for v in (min_sal, max_sal) if v is not None
        ]
        raw_salary_text = f"{currency + ' ' if currency else ''}{'-'.join(raw_salary_parts)}/year"
        compensation = (
            CompensationInfo(
                raw_text=raw_salary_text,
                min_amount=min_sal,
                max_amount=max_sal,
                currency=currency,
                period="year",
            )
            if (min_sal is not None or max_sal is not None)
            else None
        )

        industries = [
            strip_html(str(i)).strip()
            for i in (raw_item.get("jobIndustry") or [])
            if str(i).strip()
        ]
        posted_at = self._parse_iso_datetime(raw_item.get("pubDate"))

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
            departments=industries,
            posted_at=posted_at,
            compensation=compensation,
            missing_compensation=compensation is None,
            content_hash=compute_content_hash(desc_text, title=title, company=company),
            source_attribution="Jobicy",
            merged_sources=[self.source_id],
            metadata={"job_level": raw_item.get("jobLevel"), "job_type": raw_item.get("jobType")},
        )

    @staticmethod
    def _parse_float(value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            num = float(value)
            return num if num >= 0 else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _parse_iso_datetime(value: Any) -> datetime | None:
        if not value or not isinstance(value, str):
            return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
