"""Job posting, verification, deduplication, and job intelligence schemas.

Also defines `JobSourceAdapterProtocol` for clean coordination with `services/agents/discovery/`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class WorkMode(StrEnum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class VerificationStatus(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class JobPosting(BaseModel):
    """Normalized job posting returned by authorized discovery adapters."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1)
    external_id: str | None = None
    source_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    company: str = Field(..., min_length=1)
    location: str = Field(default="Unknown")
    country: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN
    url: str = Field(..., min_length=1)
    canonical_url: str | None = None
    description_text: str = Field(default="")
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = None
    posted_at: datetime | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class VerifiedJob(BaseModel):
    """Job posting after deterministic verification and deduplication."""

    model_config = ConfigDict(extra="forbid")

    posting: JobPosting
    verification_status: VerificationStatus = VerificationStatus.UNKNOWN
    verified_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    http_status: int | None = None
    closed_signals: list[str] = Field(default_factory=list)
    canonical_url: str
    content_hash: str = Field(..., min_length=16)
    dedup_key: str = Field(..., min_length=1)
    is_duplicate: bool = False
    duplicate_of: str | None = None


class JobIntelligence(BaseModel):
    """Structured semantic extraction of a verified job description."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1)
    role_normalized: str = Field(..., min_length=1)
    seniority: str = Field(default="unknown")
    language: str = Field(default="en", pattern="^(pt|en|es|other)$")
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    domain_keywords: list[str] = Field(default_factory=list)
    compensation_mentioned: bool = False
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = None
    posted_at: datetime | None = None
    evidence_quotes: list[str] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    injection_signals: list[str] = Field(default_factory=list)


@runtime_checkable
class JobSourceAdapterProtocol(Protocol):
    """Interface that discovery adapters in `services/agents/discovery/` implement."""

    source_id: str

    def fetch_jobs(self, query: dict[str, Any] | None = None) -> list[JobPosting]:
        """Fetch and return normalized JobPosting records from an authorized source."""
        ...
