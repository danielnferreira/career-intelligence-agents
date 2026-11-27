"""Workflow state, telemetry ledger, and market intelligence schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agents_runtime.schemas.cv import ATSOptimizationReport, CVPatch, FactQAReport
from agents_runtime.schemas.evidence import ProfileEvidenceBase
from agents_runtime.schemas.jobs import JobIntelligence, JobPosting, VerifiedJob
from agents_runtime.schemas.matching import MatchReport


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_HUMAN = "awaiting_human"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class UsageTelemetry(BaseModel):
    """Zero-PII telemetry entry for every LLM or agent invocation."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(..., min_length=1)
    tenant_id: str = Field(..., min_length=1)
    correlation_id: str = Field(..., min_length=1)
    workflow_name: str = Field(..., min_length=1)
    agent_name: str = Field(..., min_length=1)
    model_name: str = Field(..., min_length=1)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    estimated_cost_usd: float | None = Field(default=None, ge=0.0)
    usage_known: bool = True
    kill_switch_active: bool = False
    success: bool = True
    error_code: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MarketIntelligenceReport(BaseModel):
    """Real aggregated metrics with explicit period, sources, sample size, and limitations."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(..., min_length=1)
    period_start: datetime
    period_end: datetime
    sources: list[str] = Field(default_factory=list)
    sample_size: int = Field(default=0, ge=0)
    active_jobs_count: int = Field(default=0, ge=0)
    above_threshold_count: int = Field(default=0, ge=0)
    top_required_skills: list[tuple[str, int]] = Field(default_factory=list)
    top_missing_gaps: list[tuple[str, int]] = Field(default_factory=list)
    work_mode_distribution: dict[str, int] = Field(default_factory=dict)
    average_fit_score: float | None = Field(default=None, ge=0.0, le=100.0)
    salary_disclosure_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class WorkflowState(BaseModel):
    """Typed LangGraph workflow state shared across Discovery/Matching and CV Tailoring."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(..., min_length=1)
    tenant_id: str = Field(..., min_length=1)
    correlation_id: str = Field(..., min_length=1)
    idempotency_key: str = Field(default="")
    workflow_type: Literal["discovery_matching", "cv_tailoring"] = "discovery_matching"
    status: WorkflowStatus = WorkflowStatus.PENDING
    cancelled: bool = False
    current_node: str = "start"

    # Configuration
    min_fit_threshold: float = Field(default=80.0, ge=0.0, le=100.0)
    max_revisions: int = Field(default=2, ge=1, le=5)
    revision_count: int = Field(default=0, ge=0)
    search_query: dict[str, str] = Field(default_factory=dict)

    # Candidate evidence base
    profile_evidence: ProfileEvidenceBase | None = None

    # Discovery & Matching workflow artifacts
    raw_jobs: list[JobPosting] = Field(default_factory=list)
    verified_jobs: list[VerifiedJob] = Field(default_factory=list)
    job_intelligence: dict[str, JobIntelligence] = Field(default_factory=dict)
    match_reports: dict[str, MatchReport] = Field(default_factory=dict)
    shortlisted_job_ids: list[str] = Field(default_factory=list)
    market_intelligence: MarketIntelligenceReport | None = None

    # CV Tailoring & QA workflow artifacts
    target_job: VerifiedJob | None = None
    target_job_intelligence: JobIntelligence | None = None
    target_match_report: MatchReport | None = None
    selected_base_cv_id: str | None = None
    selected_base_cv_language: Literal["pt", "en"] | None = None
    selected_base_cv_filename: str | None = None
    cv_patch: CVPatch | None = None
    ats_report: ATSOptimizationReport | None = None
    fact_qa_report: FactQAReport | None = None
    ready_for_document_renderer: bool = False
    document_model: dict | None = None
    document_source_sha256: str | None = None

    # Human-in-the-Loop checkpoint fields
    awaiting_human_review: bool = False
    human_approved: bool | None = None
    human_feedback: str | None = None

    # Observability & errors
    errors: list[str] = Field(default_factory=list)
    usage_telemetry: list[UsageTelemetry] = Field(default_factory=list)
    completed_nodes: list[str] = Field(default_factory=list)
