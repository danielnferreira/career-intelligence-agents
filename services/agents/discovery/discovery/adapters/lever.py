"""Lever Postings Public API adapter.

Official endpoint:
  https://api.lever.co/v0/postings/{company}?mode=json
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


class LeverConfig(AdapterConfig):
    company_slug: str = Field(..., min_length=1, pattern=r"^[a-zA-Z0-9_-]+$")
    company_display_name: str | None = None
    limit: int | None = Field(default=None, ge=1)


class LeverAdapter(JobSourceAdapter):
    """Authorized public Lever Postings API adapter."""

    source_name = "Lever Postings API"
    required_allowed_hosts = frozenset({"api.lever.co"})

    def __init__(
        self,
        config: LeverConfig,
        *,
        ssrf_guard: SSRFGuard | None = None,
        rate_limiter: RateLimiter | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.source_id = f"lever:{config.company_slug}"
        super().__init__(
            config=config,
            ssrf_guard=ssrf_guard,
            rate_limiter=rate_limiter,
            client=client,
        )
        self.lever_config = config

    @property
    def endpoint_url(self) -> str:
        return f"https://api.lever.co/v0/postings/{self.lever_config.company_slug}"

    async def fetch_raw(self, telemetry: AdapterTelemetry) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"mode": "json"}
        if self.lever_config.limit is not None:
            params["limit"] = self.lever_config.limit
        payload = await self._request_json(self.endpoint_url, params=params, telemetry=telemetry)
        if not isinstance(payload, list):
            return []
        return [item for item in payload if isinstance(item, dict)]

    def normalize(self, raw_item: dict[str, Any]) -> RawJobPosting:
        external_id = str(raw_item["id"])
        title = str(raw_item.get("text") or "").strip()
        company = self.lever_config.company_display_name or self.lever_config.company_slug
        categories = raw_item.get("categories") or {}
        location = str(categories.get("location") or "").strip()

        workplace_raw = str(raw_item.get("workplaceType") or "").strip().lower()
        work_mode_map = {
            "remote": WorkMode.REMOTE,
            "hybrid": WorkMode.HYBRID,
            "onsite": WorkMode.ONSITE,
            "on-site": WorkMode.ONSITE,
        }
        work_mode = work_mode_map.get(workplace_raw) or infer_work_mode(location, title)

        url = str(raw_item.get("hostedUrl") or "").strip()
        apply_url = str(raw_item.get("applyUrl") or "").strip() or url

        # Assemble complete plain-text description from Lever's structured fields
        parts: list[str] = []
        for key in ("descriptionPlain", "openingPlain", "descriptionBodyPlain"):
            val = str(raw_item.get(key) or "").strip()
            if val and val not in parts:
                parts.append(val)
        for lst in raw_item.get("lists") or []:
            if isinstance(lst, dict):
                heading = str(lst.get("text") or "").strip()
                content = strip_html(str(lst.get("content") or ""))
                if heading or content:
                    parts.append(f"{heading}: {content}".strip(": "))
        additional = str(raw_item.get("additionalPlain") or "").strip()
        if additional:
            parts.append(additional)

        desc_text = "\n\n".join(parts).strip()
        desc_raw = str(raw_item.get("description") or desc_text)
        if work_mode == WorkMode.UNKNOWN and desc_text:
            work_mode = infer_work_mode(desc_text[:1500])

        departments: list[str] = []
        for k in ("department", "team"):
            v = str(categories.get(k) or "").strip()
            if v and v not in departments:
                departments.append(v)

        posted_at = self._parse_epoch_ms(raw_item.get("createdAt"))

        return RawJobPosting(
            source_id=self.source_id,
            external_id=external_id,
            title=title,
            company=company,
            location=location,
            work_mode=work_mode,
            url=url,
            canonical_url=canonicalize_url(url),
            apply_url=apply_url,
            description_raw=desc_raw,
            description_text=desc_text,
            departments=departments,
            posted_at=posted_at,
            compensation=None,
            missing_compensation=True,
            content_hash=compute_content_hash(desc_text, title=title, company=company),
            source_attribution="Lever",
            merged_sources=[self.source_id],
            metadata={
                "company_slug": self.lever_config.company_slug,
                "commitment": categories.get("commitment"),
                "country": raw_item.get("country"),
            },
        )

    @staticmethod
    def _parse_epoch_ms(value: Any) -> datetime | None:
        if not isinstance(value, (int, float)) or value <= 0:
            return None
        try:
            return datetime.fromtimestamp(value / 1000.0, tz=UTC)
        except (OSError, OverflowError, ValueError):
            return None
