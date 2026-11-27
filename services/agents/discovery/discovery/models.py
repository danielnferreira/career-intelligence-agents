"""Canonical Pydantic v2 models for the job discovery pipeline."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WorkMode(StrEnum):
    REMOTE = "REMOTE"
    HYBRID = "HYBRID"
    ONSITE = "ONSITE"
    UNKNOWN = "UNKNOWN"


class VerificationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


class CompensationInfo(BaseModel):
    """Explicitly stated compensation only. Never inferred or estimated."""

    model_config = ConfigDict(extra="forbid")

    raw_text: str
    currency: str | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    period: str | None = None  # e.g. "year", "month", "hour"


class RawJobPosting(BaseModel):
    """Normalized job posting produced by any JobSourceAdapter.

    Invariants:
    - `compensation` is None when salary is not explicitly stated (`missing_compensation=True`).
    - `posted_at` is None when publication date is not provided by the source (never invented).
    - `source_attribution` preserves required legal/API attribution (e.g. Remotive).
    """

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1)
    external_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    company: str = Field(..., min_length=1)
    location: str = Field(default="")
    work_mode: WorkMode = Field(default=WorkMode.UNKNOWN)
    url: str = Field(..., min_length=1)
    canonical_url: str = Field(default="")
    apply_url: str | None = None
    description_raw: str = Field(default="")
    description_text: str = Field(default="")
    language: str | None = None
    departments: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    posted_at: datetime | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    compensation: CompensationInfo | None = None
    missing_compensation: bool = True
    verification_status: VerificationStatus = Field(default=VerificationStatus.UNKNOWN)
    verified_at: datetime | None = None
    content_hash: str = Field(default="")
    source_attribution: str | None = None
    merged_sources: list[str] = Field(default_factory=list)
    alternate_urls: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AdapterTelemetry(BaseModel):
    """Structured telemetry for a single adapter execution."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    started_at: datetime
    completed_at: datetime | None = None
    duration_ms: float = 0.0
    fetched_count: int = 0
    normalized_count: int = 0
    error_count: int = 0
    rate_limited_count: int = 0
    http_status: int | None = None
    error_message: str | None = None


class VerificationResult(BaseModel):
    """Outcome of active-status verification for a job posting URL."""

    model_config = ConfigDict(extra="forbid")

    url: str
    final_url: str | None = None
    status: VerificationStatus
    http_status: int | None = None
    reason: str
    matched_marker: str | None = None
    matched_snippet: str | None = None
    redirect_chain: list[str] = Field(default_factory=list)
    verified_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DuplicateMatch(BaseModel):
    """Audit record of a duplicate job merged into a canonical posting."""

    model_config = ConfigDict(extra="forbid")

    canonical_key: str
    duplicate_source_id: str
    duplicate_external_id: str
    duplicate_url: str
    match_reason: str  # "canonical_url" | "external_id" | "content_hash" | "title_company_location"
    similarity_score: float = 1.0


class DeduplicationResult(BaseModel):
    """Output of DeduplicationEngine."""

    model_config = ConfigDict(extra="forbid")

    canonical_jobs: list[RawJobPosting]
    duplicates_merged: int = 0
    duplicate_matches: list[DuplicateMatch] = Field(default_factory=list)
