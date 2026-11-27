"""Explainable weighted matching and gap analysis schemas."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class RequirementStatus(StrEnum):
    MET = "met"
    PARTIAL = "partial"
    UNMET = "unmet"
    UNKNOWN = "unknown"


class RequirementAssessment(BaseModel):
    """Per-requirement evaluation grounded in candidate evidence."""

    model_config = ConfigDict(extra="forbid")

    requirement: str = Field(..., min_length=1)
    category: str = Field(default="skill")
    weight: float = Field(default=1.0, gt=0)
    status: RequirementStatus
    score: float = Field(..., ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(default_factory=list)
    rationale: str = Field(..., min_length=1)
    gap_action: str | None = None


class MatchReport(BaseModel):
    """Explainable fit score (0-100) kept strictly separate from confidence (0-1)."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1)
    tenant_id: str = Field(..., min_length=1)
    fit_score: float = Field(..., ge=0.0, le=100.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    assessments: list[RequirementAssessment] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    meets_threshold: bool = False
    min_fit_threshold: float = Field(default=80.0, ge=0.0, le=100.0)
    disclaimer: str = Field(
        default=(
            "Fit score reflects transparent requirement alignment against verified profile "
            "evidence. It is not an ATS approval guarantee or hiring probability."
        )
    )
