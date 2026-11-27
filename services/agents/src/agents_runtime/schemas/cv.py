"""CV adaptation, ATS optimization, and independent Fact QA schemas."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CVPatchOperation(StrEnum):
    REORDER = "reorder"
    REPHRASE = "rephrase"
    EMPHASIZE = "emphasize"
    ADD_EVIDENCE_BULLET = "add_evidence_bullet"
    UPDATE_SUMMARY = "update_summary"
    HIGHLIGHT_SKILLS = "highlight_skills"


class CVPatchItem(BaseModel):
    """Single atomic CV adaptation item. Every item MUST cite verified evidence_ids."""

    model_config = ConfigDict(extra="forbid")

    patch_id: str = Field(..., min_length=1)
    section: str = Field(..., min_length=1)
    operation: CVPatchOperation
    original_text: str | None = None
    proposed_text: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    claimed_companies: list[str] = Field(default_factory=list)
    claimed_roles: list[str] = Field(default_factory=list)
    claimed_dates: list[str] = Field(default_factory=list)
    claimed_metrics: list[str] = Field(default_factory=list)
    claimed_technologies: list[str] = Field(default_factory=list)
    claimed_certifications: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def validate_non_empty_evidence_ids(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        if not cleaned:
            raise ValueError("Every CVPatchItem must cite at least one verified evidence_id.")
        return cleaned


class CVPatch(BaseModel):
    """Structured patch set produced by CV Architect before ATS & Fact QA."""

    model_config = ConfigDict(extra="forbid")

    patch_set_id: str = Field(..., min_length=1)
    tenant_id: str = Field(..., min_length=1)
    job_id: str = Field(..., min_length=1)
    base_cv_id: str = Field(..., min_length=1)
    target_language: Literal["pt", "en"]
    target_filename: str = Field(..., min_length=1)
    items: list[CVPatchItem] = Field(default_factory=list)
    preserved_chronology: bool = True
    revision: int = Field(default=1, ge=1)


class ATSOptimizationReport(BaseModel):
    """Evidence-backed ATS keyword alignment without keyword stuffing."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1)
    matched_keywords: list[str] = Field(default_factory=list)
    missing_evidence_backed_keywords: list[str] = Field(default_factory=list)
    unbacked_jd_keywords_excluded: list[str] = Field(default_factory=list)
    keyword_coverage_ratio: float = Field(..., ge=0.0, le=1.0)
    stuffing_detected: bool = False
    recommendations: list[str] = Field(default_factory=list)
    disclaimer: str = Field(
        default=(
            "ATS optimization improves semantic clarity using verified evidence only; "
            "it does not guarantee automated screening passage."
        )
    )


class FactQAVerdict(StrEnum):
    PASS = "pass"  # noqa: S105 - factual QA verdict, not a credential.
    NEEDS_HUMAN_REVIEW = "needs_human_review"
    BLOCKED = "blocked"


class FactQAFinding(BaseModel):
    """Single verification finding emitted by FactQAAgent."""

    model_config = ConfigDict(extra="forbid")

    patch_id: str = Field(..., min_length=1)
    severity: Literal["blocker", "warning", "info"]
    claim_type: Literal[
        "company",
        "role",
        "date",
        "metric",
        "technology",
        "certification",
        "evidence_missing",
        "chronology",
        "uncertain_alignment",
    ]
    claimed_value: str
    reason: str
    referenced_evidence_ids: list[str] = Field(default_factory=list)


class FactQAReport(BaseModel):
    """Independent verification outcome gating final CV rendering."""

    model_config = ConfigDict(extra="forbid")

    verdict: FactQAVerdict
    findings: list[FactQAFinding] = Field(default_factory=list)
    checked_items_count: int = Field(default=0, ge=0)
    blocking_count: int = Field(default=0, ge=0)
    warning_count: int = Field(default=0, ge=0)
    requires_human_review: bool = False
    summary: str = Field(..., min_length=1)
