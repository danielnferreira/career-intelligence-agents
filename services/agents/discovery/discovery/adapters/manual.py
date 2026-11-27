"""ManualImportAdapter for user-pasted job descriptions / URLs.

Provides a compliant path for non-automatable sources (e.g. authenticated portals)
without scraping, CAPTCHA bypassing, or automated crawling.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..deduplication import canonicalize_url, compute_content_hash
from ..models import AdapterTelemetry, CompensationInfo, RawJobPosting, WorkMode
from .base import AdapterConfig, JobSourceAdapter, infer_work_mode, strip_html


class ManualJobInput(BaseModel):
    """User-supplied job posting payload."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1)
    company: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    url: str | None = None
    location: str = ""
    work_mode: WorkMode | None = None
    salary_text: str | None = None
    posted_at: datetime | None = None
    language: str | None = None


class ManualImportAdapter(JobSourceAdapter):
    """Zero-network adapter normalizing manually pasted job postings."""

    source_id = "manual_import"
    source_name = "Manual User Import"

    def __init__(
        self,
        items: list[ManualJobInput],
        config: AdapterConfig | None = None,
    ) -> None:
        super().__init__(config=config)
        self._items = items

    async def fetch_raw(self, telemetry: AdapterTelemetry) -> list[dict[str, Any]]:
        return [item.model_dump() for item in self._items]

    def normalize(self, raw_item: dict[str, Any]) -> RawJobPosting:
        title = str(raw_item["title"]).strip()
        company = str(raw_item["company"]).strip()
        raw_desc = str(raw_item["description"])
        desc_text = strip_html(raw_desc)
        location = str(raw_item.get("location") or "").strip()
        url = str(raw_item.get("url") or "").strip()

        content_hash = compute_content_hash(desc_text, title=title, company=company)
        external_id = hashlib.sha256(
            f"{company}|{title}|{url or content_hash}".encode()
        ).hexdigest()[:16]

        if not url:
            url = f"manual://import/{external_id}"
            canon = url
        else:
            canon = canonicalize_url(url)

        work_mode = raw_item.get("work_mode") or infer_work_mode(location, title, desc_text)
        salary_raw = str(raw_item.get("salary_text") or "").strip()
        compensation = CompensationInfo(raw_text=salary_raw) if salary_raw else None

        posted_at = raw_item.get("posted_at")
        if isinstance(posted_at, datetime) and posted_at.tzinfo is None:
            posted_at = posted_at.replace(tzinfo=UTC)

        return RawJobPosting(
            source_id=self.source_id,
            external_id=external_id,
            title=title,
            company=company,
            location=location,
            work_mode=work_mode,
            url=url,
            canonical_url=canon,
            apply_url=url if not url.startswith("manual://") else None,
            description_raw=raw_desc,
            description_text=desc_text,
            language=raw_item.get("language"),
            posted_at=posted_at,
            compensation=compensation,
            missing_compensation=compensation is None,
            content_hash=content_hash,
            source_attribution="Manual Import",
            merged_sources=[self.source_id],
        )
