"""Greenhouse Job Board Public API adapter.

Official endpoint:
  https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import Field

from ..deduplication import canonicalize_url, compute_content_hash
from ..models import AdapterTelemetry, RawJobPosting, WorkMode
from ..rate_limit import RateLimiter
from ..security import SSRFGuard
from .base import AdapterConfig, JobSourceAdapter, infer_work_mode, strip_html


class GreenhouseConfig(AdapterConfig):
    board_token: str = Field(..., min_length=1, pattern=r"^[a-zA-Z0-9_-]+$")
    company_display_name: str | None = None
    include_content: bool = True
    limit: int | None = Field(default=None, ge=1)


class GreenhouseAdapter(JobSourceAdapter):
    """Authorized public Greenhouse Job Board API adapter."""

    source_name = "Greenhouse Job Board API"
    required_allowed_hosts = frozenset({"boards-api.greenhouse.io"})

    def __init__(
        self,
        config: GreenhouseConfig,
        *,
        ssrf_guard: SSRFGuard | None = None,
        rate_limiter: RateLimiter | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.source_id = f"greenhouse:{config.board_token}"
        super().__init__(
            config=config,
            ssrf_guard=ssrf_guard,
            rate_limiter=rate_limiter,
            client=client,
        )
        self.gh_config = config

    @property
    def endpoint_url(self) -> str:
        return f"https://boards-api.greenhouse.io/v1/boards/{self.gh_config.board_token}/jobs"

    async def fetch_raw(self, telemetry: AdapterTelemetry) -> list[dict[str, Any]]:
        params = {"content": "true"} if self.gh_config.include_content else None
        payload = await self._request_json(self.endpoint_url, params=params, telemetry=telemetry)
        jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        if self.gh_config.limit is not None:
            jobs = jobs[: self.gh_config.limit]
        return [j for j in jobs if isinstance(j, dict)]

    def normalize(self, raw_item: dict[str, Any]) -> RawJobPosting:
        external_id = str(raw_item["id"])
        title = str(raw_item.get("title") or "").strip()
        company = (
            str(raw_item.get("company_name") or "").strip()
            or self.gh_config.company_display_name
            or self.gh_config.board_token
        )
        loc_obj = raw_item.get("location")
        location = (
            str(loc_obj.get("name") or "").strip()
            if isinstance(loc_obj, dict)
            else str(loc_obj or "").strip()
        )
        url = str(raw_item.get("absolute_url") or "").strip()
        raw_html = str(raw_item.get("content") or "")
        desc_text = strip_html(raw_html)

        departments = [
            str(d["name"]).strip()
            for d in raw_item.get("departments", [])
            if isinstance(d, dict) and d.get("name")
        ]

        posted_at = self._parse_iso_datetime(
            raw_item.get("first_published") or raw_item.get("updated_at")
        )
        work_mode = infer_work_mode(location, title)
        if work_mode == WorkMode.UNKNOWN and desc_text:
            work_mode = infer_work_mode(desc_text[:1500])

        return RawJobPosting(
            source_id=self.source_id,
            external_id=external_id,
            title=title,
            company=company,
            location=location,
            work_mode=work_mode,
            url=url,
            canonical_url=canonicalize_url(url),
            apply_url=url,
            description_raw=raw_html,
            description_text=desc_text,
            language=raw_item.get("language"),
            departments=departments,
            posted_at=posted_at,
            compensation=None,
            missing_compensation=True,
            content_hash=compute_content_hash(desc_text, title=title, company=company),
            source_attribution="Greenhouse",
            merged_sources=[self.source_id],
            metadata={"board_token": self.gh_config.board_token},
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
