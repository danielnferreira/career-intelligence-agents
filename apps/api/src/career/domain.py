"""Versioned API domain contracts. Source content is data, never executable instructions."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from career.models import ApplicationStatus, ProfileInput, StrictModel, WorkerEvent

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Filename = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,100}\.pdf$")]


class Language(StrEnum):
    PT = "PT"
    EN = "EN"


class VerificationStatus(StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class Provenance(StrictModel):
    source: str
    url: str | None = None
    collected_at: AwareDatetime | None = None
    verified_at: AwareDatetime | None = None
    excerpt: str | None = Field(default=None, max_length=100000)
    content_hash: Digest | None = None
    source_version: str | None = None


class UserData(StrictModel):
    locale: Literal["pt-BR", "en"] = "pt-BR"
    consent_version: str
    consent_at: AwareDatetime


class TenantData(StrictModel):
    owner_id: str
    kind: Literal["personal"] = "personal"
    retention_days: int = Field(default=365, ge=1, le=3650)
    download_name_pt: Filename = "CV_Candidate_2026_PT.pdf"
    download_name_en: Filename = "CV_Candidate_2026_EN.pdf"


class ProfileData(ProfileInput):
    evidence_ids: list[Identifier] = Field(default_factory=list, max_length=1000)


class EvidenceData(StrictModel):
    document_id: Identifier
    language: Language
    page: int = Field(ge=1, le=20)
    category: Literal[
        "experience",
        "skill",
        "education",
        "certification",
        "metric",
        "language",
        "project",
        "summary",
    ]
    section: str = Field(min_length=1, max_length=200)
    excerpt: str = Field(min_length=1, max_length=10000)
    verified: bool = False
    user_verified: bool = False
    provenance: Provenance
    company: str | None = None
    role: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    metrics: list[str] = Field(default_factory=list, max_length=100)
    technologies: list[str] = Field(default_factory=list, max_length=100)
    certifications: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def anchored_claims(self):
        quote = " ".join(self.excerpt.casefold().split())
        for claim in [
            self.company,
            self.role,
            self.start_date,
            self.end_date,
            *self.metrics,
            *self.technologies,
            *self.certifications,
        ]:
            if claim and " ".join(claim.casefold().split()) not in quote:
                raise ValueError("Structured evidence claims must occur in the cited excerpt")
        return self


class Compensation(StrictModel):
    minimum: float | None = Field(default=None, ge=0)
    maximum: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    period: Literal["hour", "month", "year"] | None = None

    @model_validator(mode="after")
    def range_valid(self):
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Invalid compensation range")
        return self


class JobData(StrictModel):
    assessment_id: Identifier | None = None
    fit_score: float | None = Field(default=None, ge=0, le=100)
    assessment_profile_version: int | None = None
    ai_summary: str | None = Field(default=None, max_length=2000)
    title: str = Field(min_length=1, max_length=300)
    company: str | None = Field(default=None, max_length=300)
    description: str = Field(min_length=1, max_length=100000)
    status: VerificationStatus = VerificationStatus.UNKNOWN
    salary: Compensation | None = None
    source: str
    content_hash: Digest
    verified_at: AwareDatetime | None = None
    canonical_url: str | None = None
    location: str | None = None
    work_mode: Literal["remote", "hybrid", "onsite", "unknown"] = "unknown"
    language: Language | None = None
    archived: bool = False
    trust: Literal["untrusted_source_data"] = "untrusted_source_data"


class JobSourceData(StrictModel):
    name: str
    url: str
    license_reference: str | None = None
    enabled: bool = False
    last_fetched_at: AwareDatetime | None = None


class JobSnapshotData(StrictModel):
    job_id: Identifier
    job_version: int = Field(ge=1)
    description: str = Field(min_length=1, max_length=100000)
    content_hash: Digest
    provenance: Provenance


class RequirementData(StrictModel):
    job_snapshot_id: Identifier
    text: str = Field(min_length=1, max_length=10000)
    mandatory: bool
    category: str
    weight: float = Field(gt=0, le=100)
    provenance: Provenance


class RequirementAssessment(StrictModel):
    requirement_id: Identifier
    status: Literal["met", "partial", "gap", "unknown"]
    evidence_ids: list[Identifier] = Field(default_factory=list, max_length=100)
    score: float = Field(ge=0, le=1)
    weight: float = Field(gt=0, le=100)
    rationale: str = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def evidence_required(self):
        if self.status in ("met", "partial") and not self.evidence_ids:
            raise ValueError("Positive assessments require evidence")
        if self.status in ("gap", "unknown") and self.score != 0:
            raise ValueError("Unproven requirements cannot earn score")
        return self


class MatchAssessmentData(StrictModel):
    job_id: Identifier
    job_snapshot_id: Identifier
    profile_version: int = Field(ge=1)
    weights_version: str
    confidence: float = Field(ge=0, le=1)
    fit_score: float = Field(ge=0, le=100)
    summary: str | None = Field(default=None, max_length=2000)
    assessments: list[RequirementAssessment] = Field(min_length=1, max_length=500)
    disclaimer: str = (
        "Estimated evidence alignment; not hiring probability or an official ATS score."
    )

    @model_validator(mode="after")
    def score_consistent(self):
        total = sum(item.weight for item in self.assessments)
        computed = 100 * sum(item.weight * item.score for item in self.assessments) / total
        if abs(self.fit_score - computed) > 0.01:
            raise ValueError("Score must match its explained components")
        return self


class PageText(StrictModel):
    page: int = Field(ge=1, le=20)
    text: str = Field(max_length=500000)


class ResumeTemplateData(StrictModel):
    sha256: Digest
    size: int = Field(gt=0, le=10485760)
    mime_type: Literal["application/pdf"]
    page_count: int = Field(ge=1, le=20)
    language: Language
    object_key: str
    filename: Filename
    source: Literal["authenticated_upload"]
    pages: list[PageText] = Field(default_factory=list, max_length=20)
    trust: Literal["untrusted_source_data"]
    evidence_review: Literal["pending", "reviewed"] = "pending"


class ResumeDiff(StrictModel):
    id: Identifier
    section: str = Field(min_length=1, max_length=200)
    base_text: str = Field(max_length=10000)
    tailored_text: str = Field(min_length=1, max_length=10000)
    status: Literal["MODIFIED", "UNCHANGED", "ADDED", "REMOVED"]
    evidence_ids: list[Identifier] = Field(min_length=1, max_length=100)


class ResumePublication(StrictModel):
    """Trusted worker result; no caller-selected tenant or object path."""

    version_id: Identifier
    job_id: Identifier
    job_snapshot_id: Identifier
    profile_version: int = Field(ge=1)
    template_id: Identifier
    language: Language
    evidence_ids: list[Identifier] = Field(min_length=1, max_length=1000)
    changes: list[str] = Field(min_length=1, max_length=500)
    model_used: str = Field(min_length=1, max_length=200)
    sha256: Digest
    factual_qa: Literal["passed"]
    text_qa: Literal["passed"]
    visual_qa: Literal["passed"]
    expected_page_count: int = Field(default=4, ge=1, le=20)
    diff_segments: list[ResumeDiff] = Field(default_factory=list, max_length=500)


class ResumeVersionData(ResumePublication):
    object_key: str
    filename: Filename
    page_count: int = Field(ge=1, le=20)
    size: int = Field(gt=0)
    approval: Literal["needs_human_review", "approved"] = "needs_human_review"
    approved_by: str | None = None
    approved_at: AwareDatetime | None = None


class WorkflowRunData(StrictModel):
    state: Literal[
        "queued", "running", "cancel_requested", "cancelled", "succeeded", "failed", "dead_letter"
    ]
    attempts: int = Field(ge=0, le=5)
    fingerprint: Digest
    event: WorkerEvent
    lease_token: str | None = None
    lease_expires_at: AwareDatetime | None = None
    retry_after: AwareDatetime | None = None
    last_error_code: str | None = None
    token_budget: int | None = Field(default=None, ge=0)
    used_tokens: int = Field(default=0, ge=0)
    reserved_period: str | None = None
    completed_at: AwareDatetime | None = None
    result_version_ids: list[Identifier] = Field(default_factory=list)
    dispatch_id: str | None = None
    last_dispatched_at: AwareDatetime | None = None


class AgentRunData(StrictModel):
    run_id: Identifier
    agent: str = Field(min_length=1, max_length=100)
    state: Literal["running", "succeeded", "failed", "cancelled"]
    started_at: AwareDatetime
    completed_at: AwareDatetime | None = None
    error_code: str | None = None


class ApplicationData(StrictModel):
    job_id: Identifier
    status: ApplicationStatus
    manually_confirmed: bool = False
    stage: str | None = None
    external_submission_url: str | None = None
    submitted_at: AwareDatetime | None = None
    resume_version_id: Identifier | None = None
    notes: str = ""


class UsageEventData(StrictModel):
    run_id: Identifier
    agent: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=200)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    usage_known: bool = True
    billed_cost_usd: float | None = Field(default=None, ge=0)
    latency_ms: float = Field(ge=0)
    success: bool
    error_code: str | None = Field(default=None, pattern=r"^[A-Z0-9_]{1,80}$")


class AuditEventData(StrictModel):
    actor: str
    operation: str
    resource_type: str
    resource_id: str
    correlation_id: str


class MarketInsightData(StrictModel):
    period_start: AwareDatetime
    period_end: AwareDatetime
    sample_size: int = Field(ge=0)
    sources: list[str]
    limitations: list[str]
    summary: str


class JobFilters(StrictModel):
    status: VerificationStatus | None = None
    source: str | None = Field(default=None, max_length=100)
    work_mode: Literal["remote", "hybrid", "onsite", "unknown"] | None = None
    archived: bool | None = None
    search: str | None = Field(default=None, min_length=2, max_length=100)


class JobSort(StrEnum):
    ID_ASC = "id"
    NEWEST = "-created_at"
    OLDEST = "created_at"
    TITLE = "data.title"


class RetentionPolicy(StrictModel):
    days: int = Field(default=365, ge=1, le=3650)
    purpose: str = Field(min_length=1, max_length=500)


DOMAIN_MODELS = [
    UserData,
    TenantData,
    ProfileData,
    EvidenceData,
    ResumeTemplateData,
    ResumeVersionData,
    JobData,
    JobSourceData,
    JobSnapshotData,
    RequirementData,
    MatchAssessmentData,
    WorkflowRunData,
    AgentRunData,
    ApplicationData,
    UsageEventData,
    AuditEventData,
    MarketInsightData,
    RetentionPolicy,
]
