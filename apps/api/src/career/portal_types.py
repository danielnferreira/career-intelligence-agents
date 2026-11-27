from datetime import datetime
from enum import StrEnum

import strawberry
from strawberry.scalars import JSON


@strawberry.enum
class ApplicationStage(StrEnum):
    DISCOVERED = "DISCOVERED"
    SHORTLISTED = "SHORTLISTED"
    CV_DRAFTING = "CV_DRAFTING"
    CV_APPROVED = "CV_APPROVED"
    READY_TO_APPLY = "READY_TO_APPLY"
    APPLIED_MANUALLY = "APPLIED_MANUALLY"
    INTERVIEWING = "INTERVIEWING"
    OFFER = "OFFER"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


@strawberry.enum
class DocumentLanguage(StrEnum):
    PT = "PT"
    EN = "EN"


@strawberry.type
class SalaryRange:
    min: float | None
    max: float | None
    currency: str | None
    period: str | None
    disclosed: bool


@strawberry.type
class EvidenceCitation:
    id: strawberry.ID
    source_document_id: strawberry.ID
    source_language: DocumentLanguage
    source_page: int
    section: str
    excerpt: str
    origin: str
    verified_by_user: bool


@strawberry.type
class JobRequirement:
    id: strawberry.ID
    text: str
    mandatory: bool
    matched_evidence_ids: list[str]
    is_gap: bool


@strawberry.type
class Opportunity:
    id: strawberry.ID
    title: str
    company: str | None
    ats_source: str
    canonical_url: str | None
    verification_status: str
    verified_at: datetime | None
    verification_reason: str | None
    work_mode: str
    location: str | None
    language: DocumentLanguage | None
    fit_score: float | None
    confidence_score: float | None
    gaps_count: int
    merged_sources_count: int
    posted_at: datetime | None
    discovered_at: datetime
    prompt_injection_flagged: bool
    salary: SalaryRange | None
    stage: ApplicationStage
    sanitized_description: str
    ai_summary: str | None
    requirements: list[JobRequirement]
    matched_evidence: list[EvidenceCitation]
    gaps: list[str]


@strawberry.type
class DiffSegment:
    id: str
    section: str
    base_text: str
    tailored_text: str
    status: str
    evidence_ids: list[str]


@strawberry.type
class QaCheckItem:
    id: str
    label: str
    status: str


@strawberry.type
class TailoredResume:
    id: strawberry.ID
    job_id: strawberry.ID
    job_title: str
    company: str | None
    language: DocumentLanguage
    version_number: int
    official_filename: str
    storage_object_key: str
    sha256: str
    created_at: datetime
    fact_qa_status: str
    visual_qa_status: str
    selectable_text_verified: bool
    page_count: int
    overflow_detected: bool
    approval_status: str
    approved_at: datetime | None
    diff_segments: list[DiffSegment]
    fact_qa_checks: list[QaCheckItem]
    evidence_map: list[EvidenceCitation]


@strawberry.type
class BaseCvDocument:
    id: strawberry.ID
    language: DocumentLanguage
    filename: str
    sha256: str
    uploaded_at: datetime
    page_count: int
    immutable: bool


@strawberry.type
class AgentDagNode:
    id: str
    label: str
    status: str
    model_used: str | None
    latency_ms: float | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None


@strawberry.type
class AgentLogEntry:
    timestamp: datetime
    level: str
    node_id: str
    message: str


@strawberry.type
class AgentRunRecord:
    run_id: strawberry.ID
    version: int
    correlation_id: str
    workflow_name: str
    trigger: str
    status: str
    started_at: datetime
    updated_at: datetime
    checkpoint_id: str | None
    model_tier: str | None
    total_tokens: int
    estimated_cost_usd: float | None
    error_code: str | None
    error_message: str | None
    nodes: list[AgentDagNode]
    sanitized_logs: list[AgentLogEntry]


@strawberry.type
class DashboardSummary:
    active_verified_jobs: int
    high_fit_jobs_count: int
    cvs_awaiting_review: int
    manual_applications_active: int
    last_discovery_run_at: datetime | None
    pipeline_counts: JSON
    priority_opportunities: list[Opportunity]
    active_runs: list[AgentRunRecord]


@strawberry.type
class SkillCoverage:
    skill: str
    demand_count: int
    candidate_has_evidence: bool


@strawberry.type
class WorkModeCount:
    mode: str
    count: int


@strawberry.type
class SourceHealth:
    source: str
    active_jobs: int
    last_fetched_at: datetime | None
    healthy: bool | None


@strawberry.type
class MarketIntelligence:
    sample_size: int
    period_start: datetime | None
    period_end: datetime | None
    sources: list[str]
    limitations: list[str]
    salary_disclosure_rate_pct: float | None
    skill_coverage: list[SkillCoverage]
    work_mode_breakdown: list[WorkModeCount]
    source_health: list[SourceHealth]


@strawberry.type
class ModelUsage:
    model: str
    calls: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None


@strawberry.type
class AgentUsage:
    agent_name: str
    runs: int
    total_tokens: int
    estimated_cost_usd: float | None


@strawberry.type
class AiUsageSummary:
    period_label: str
    monthly_budget_usd: float | None
    estimated_spend_usd: float | None
    billed_spend_usd: float | None
    last_billing_sync_at: datetime | None
    kill_switch_active: bool
    quota_status: str
    by_model: list[ModelUsage]
    by_agent: list[AgentUsage]


@strawberry.input
class OpportunityFilterInput:
    search: str | None = None
    verification_status: str | None = None
    work_mode: str | None = None
    source: str | None = None
    min_fit_score: float | None = None
    has_salary_only: bool = False
    limit: int = 50


@strawberry.input
class ManualApplicationInput:
    job_id: strawberry.ID
    external_submission_url: str
    submitted_at_iso: datetime
    confirmed: bool = False
    attached_resume_version_id: strawberry.ID | None = None
    notes: str = ""


@strawberry.type
class ApplicationResult:
    id: strawberry.ID
    stage: ApplicationStage


@strawberry.type
class RunResult:
    run_id: strawberry.ID
    status: str


@strawberry.type
class PrivacyResult:
    operation_id: strawberry.ID
    accepted: bool
    deleted: bool
    status: str
    correlation_id: str
