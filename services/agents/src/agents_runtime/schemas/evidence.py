"""Candidate evidence base schemas for strict anti-hallucination grounding."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class EvidenceCategory(StrEnum):
    EXPERIENCE = "experience"
    SKILL = "skill"
    EDUCATION = "education"
    CERTIFICATION = "certification"
    PROJECT = "project"
    METRIC = "metric"
    LANGUAGE = "language"
    SUMMARY = "summary"


class EvidenceItem(BaseModel):
    """Single immutable, verifiable fact extracted from the candidate's base CVs."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(..., min_length=1)
    category: EvidenceCategory
    document_id: str = Field(..., min_length=1)
    language: Literal["pt", "en"] = "en"
    page: int | None = Field(default=None, ge=1)
    section: str = Field(..., min_length=1)
    excerpt: str = Field(..., min_length=1)
    company: str | None = None
    role: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    metrics: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    verified: bool = True


class ProfileEvidenceBase(BaseModel):
    """Tenant-scoped verified evidence base for a candidate."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(..., min_length=1)
    candidate_id: str = Field(..., min_length=1)
    candidate_name: str = Field(..., min_length=1)
    base_cv_pt_id: str | None = None
    base_cv_en_id: str | None = None
    base_cv_pt_filename: str = "CV_Candidate_2026_PT.pdf"
    base_cv_en_filename: str = "CV_Candidate_2026_EN.pdf"
    items: list[EvidenceItem] = Field(default_factory=list)

    def get_by_id(self, evidence_id: str) -> EvidenceItem | None:
        for item in self.items:
            if item.evidence_id == evidence_id:
                return item
        return None

    def all_evidence_ids(self) -> set[str]:
        return {item.evidence_id for item in self.items if item.verified}

    def known_companies(self) -> set[str]:
        return {
            item.company.strip().lower() for item in self.items if item.verified and item.company
        }

    def known_roles(self) -> set[str]:
        return {item.role.strip().lower() for item in self.items if item.verified and item.role}

    def known_dates(self) -> set[str]:
        dates: set[str] = set()
        for item in self.items:
            if not item.verified:
                continue
            if item.start_date:
                dates.add(item.start_date.strip().lower())
            if item.end_date:
                dates.add(item.end_date.strip().lower())
        return dates

    def known_metrics(self) -> set[str]:
        metrics: set[str] = set()
        for item in self.items:
            if item.verified:
                for metric in item.metrics:
                    metrics.add(metric.strip().lower())
        return metrics

    def known_technologies(self) -> set[str]:
        techs: set[str] = set()
        for item in self.items:
            if item.verified:
                for tech in item.technologies:
                    techs.add(tech.strip().lower())
        return techs

    def known_certifications(self) -> set[str]:
        certs: set[str] = set()
        for item in self.items:
            if item.verified:
                for cert in item.certifications:
                    certs.add(cert.strip().lower())
        return certs
