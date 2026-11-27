"""Pydantic v2 domain models for CV ingestion, layout specification, patching, storage, and QA."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CVLanguage(StrEnum):
    PT = "PT"
    EN = "EN"


class FactQAStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class EvidenceAnchor(BaseModel):
    """Immutable provenance anchor linking any extracted fact back to a base CV page."""

    model_config = ConfigDict(frozen=True)

    evidence_id: str = Field(..., min_length=3)
    source_doc: Literal["PT", "EN", "PT+EN"]
    page: int | str
    excerpt: str = Field(..., min_length=1)
    version: str = Field(default="2026-base")
    validation_status: Literal["verified_from_base_cv"] = "verified_from_base_cv"


class CVExperienceAchievement(BaseModel):
    """Single bullet point inside a role or client engagement."""

    bullet_id: str
    evidence_id: str
    lead_label: str | None = None
    text: str = Field(..., min_length=1)


class CVClientEngagement(BaseModel):
    """Sub-client heading and bullets within a consulting role."""

    client_heading: str = Field(..., min_length=1)
    achievements: list[CVExperienceAchievement] = Field(default_factory=list)


class CVExperienceEntry(BaseModel):
    """Reverse-chronological role block."""

    experience_id: str
    company: str = Field(..., min_length=1)
    role_title: str = Field(..., min_length=1)
    location: str = Field(..., min_length=1)
    date_range: str = Field(..., min_length=1)
    overview: str | None = None
    achievements: list[CVExperienceAchievement] = Field(default_factory=list)
    client_engagements: list[CVClientEngagement] = Field(default_factory=list)


class CVEducationEntry(BaseModel):
    """Degree, exchange, or executive extension entry."""

    education_id: str
    evidence_id: str
    entry_type: Literal["degree", "exchange", "executive_extension"] = "degree"
    bold_prefix: str = Field(..., min_length=1)
    separator: str = " — "
    regular_detail: str = Field(..., min_length=1)


class CVCertificationEntry(BaseModel):
    """Certification bullet item."""

    certification_id: str
    evidence_id: str
    name: str = Field(..., min_length=1)


class CVDocumentModel(BaseModel):
    """Structured representation of a complete 4-page executive CV ready for rendering."""

    language: CVLanguage
    version: str = "2026-base"
    full_name: str = Field(..., min_length=1)
    headline: str = Field(..., min_length=1)
    location: str = Field(..., min_length=1)
    email: str = Field(..., min_length=3)
    phone: str = Field(..., min_length=3)
    linkedin_url: str = Field(..., min_length=5)
    citizenship: str | None = None
    summary_paragraphs: list[str] = Field(..., min_length=1)
    experiences: list[CVExperienceEntry] = Field(..., min_length=1)
    education: list[CVEducationEntry] = Field(default_factory=list)
    certifications: list[CVCertificationEntry] = Field(default_factory=list)

    @property
    def section_titles(self) -> dict[str, str]:
        if self.language == CVLanguage.PT:
            return {
                "summary": "RESUMO PROFISSIONAL",
                "experience": "EXPERIÊNCIA PROFISSIONAL",
                "education": "FORMAÇÃO ACADÊMICA",
                "extensions": "Extensões & Educação Executiva:",
                "certifications": "CERTIFICAÇÕES",
            }
        return {
            "summary": "PROFESSIONAL SUMMARY",
            "experience": "PROFESSIONAL EXPERIENCE",
            "education": "EDUCATION",
            "extensions": "Executive Education & Extensions:",
            "certifications": "CERTIFICATIONS",
        }


class CVBulletPatch(BaseModel):
    """Tailored rewrite of an existing bullet, backed by verified evidence IDs."""

    bullet_id: str
    new_text: str = Field(..., min_length=1)
    new_lead_label: str | None = None
    supporting_evidence_ids: list[str] = Field(..., min_length=1)


class CVPatch(BaseModel):
    """Proposed or Fact-QA-approved tailoring patch for a specific job application."""

    patch_id: str
    job_id: str
    target_language: CVLanguage
    fact_qa_status: FactQAStatus = FactQAStatus.PENDING
    fact_qa_notes: list[str] = Field(default_factory=list)
    new_headline: str | None = None
    new_summary_paragraphs: list[str] | None = None
    bullet_patches: list[CVBulletPatch] = Field(default_factory=list)


class LayoutSpec(BaseModel):
    """Exact visual geometry and typography tokens extracted from the official 2026 base CVs."""

    template_id: str = "executive-2026-a4-v1"
    page_width_pt: float = 595.32
    page_height_pt: float = 841.92
    margin_top_pt: float = 50.4
    margin_right_pt: float = 52.44
    margin_bottom_pt: float = 52.05
    margin_left_pt: float = 54.0
    header_left_pt: float = 59.4
    rule_x_start_pt: float = 52.56
    rule_x_end_pt: float = 542.88
    rule_height_pt: float = 1.44

    # 4-color executive palette
    color_primary_accent: str = "#156082"
    color_heading_dark: str = "#1E293B"
    color_body_text: str = "#28323C"
    color_muted_meta: str = "#5A6978"

    # Typography scale (pt)
    font_size_name_pt: float = 20.04
    font_size_headline_pt: float = 9.48
    line_height_headline_pt: float = 13.2
    font_size_contact_pt: float = 9.0
    line_height_contact_pt: float = 12.72
    font_size_section_pt: float = 12.0
    font_size_company_pt: float = 11.04
    font_size_role_pt: float = 10.56
    font_size_meta_pt: float = 9.48
    font_size_subclient_pt: float = 9.96
    font_size_body_pt: float = 9.96
    line_height_body_pt: float = 14.04
    font_size_bullet_glyph_pt: float = 9.48

    bullet_x_pt: float = 68.4
    bullet_text_first_x_pt: float = 77.4
    bullet_gap_pt: float = 4.4
    paragraph_gap_pt: float = 6.0

    # Top-right circular headshot bbox on Page 1
    photo_bbox_pt: tuple[float, float, float, float] = (480.6, 50.4, 535.56, 105.48)


class IngestionResult(BaseModel):
    """Output of immutable base CV validation and text extraction."""

    filename: str
    language: CVLanguage
    size_bytes: int
    page_count: int
    sha256: str
    pdf_format: str
    selectable_text_verified: bool
    page_texts: list[str]
    page_dimensions_pt: list[tuple[float, float]]
    extracted_evidence: list[EvidenceAnchor] = Field(default_factory=list)


class StoredArtifact(BaseModel):
    """Metadata for a privately stored, collision-free tailored CV artifact."""

    tenant_id: str
    job_id: str
    version_id: str
    official_filename: str
    object_path: str
    content_disposition: str
    sha256: str
    size_bytes: int
    storage_uri: str
    qa_passed: bool = True
    gcs_generation: int | None = None


class TextQAResult(BaseModel):
    """Automated text extractability and content integrity gate result."""

    passed: bool
    selectable_text_chars: int
    pages_with_text: int
    total_pages: int
    missing_sections: list[str] = Field(default_factory=list)
    missing_snippets: list[str] = Field(default_factory=list)
    encoding_issues: list[str] = Field(default_factory=list)


class VisualQAResult(BaseModel):
    """Automated visual layout, geometry, and font gate result."""

    passed: bool
    page_count: int
    expected_page_count: int | None = None
    page_count_matches: bool
    blank_pages: list[int] = Field(default_factory=list)
    overflow_violations: list[str] = Field(default_factory=list)
    page_size_violations: list[str] = Field(default_factory=list)
    font_issues: list[str] = Field(default_factory=list)


class DocumentQAReport(BaseModel):
    """Combined blocking QA gate report required before marking a CV ready_for_review."""

    passed: bool
    text_qa: TextQAResult
    visual_qa: VisualQAResult


class ResumeMetadata(BaseModel):
    """Firestore metadata record for a tailored CV version (Master Prompt Section 20)."""

    tenant_id: str
    job_id: str
    job_snapshot: dict[str, str] = Field(default_factory=dict)
    version_id: str
    base_cv_sha256: str
    language: CVLanguage
    sha256: str
    created_at_utc: str
    agents_used: list[str] = Field(default_factory=list)
    model_used: str = ""
    diff_summary: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    fact_qa_status: FactQAStatus
    visual_qa_passed: bool
    text_qa_passed: bool
    status: Literal["draft", "blocked", "ready_for_review", "approved"] = "draft"
    approved_by: str | None = None
    gcs_object_path: str
    official_filename: str
