"""Additive typed GraphQL views. Legacy JSON operations remain compatible."""

from datetime import datetime

import strawberry

from career.domain import (
    AgentRunData,
    ApplicationData,
    Compensation,
    EvidenceData,
    JobData,
    JobFilters,
    JobSort,
    Language,
    MarketInsightData,
    MatchAssessmentData,
    PageText,
    ProfileData,
    Provenance,
    RequirementAssessment,
    ResumeDiff,
    ResumeTemplateData,
    ResumeVersionData,
    UsageEventData,
    VerificationStatus,
    WorkflowRunData,
)
from career.models import ApplicationStatus, Preferences, ProfileInput

strawberry.enum(Language)
strawberry.enum(VerificationStatus)
strawberry.enum(JobSort)
strawberry.enum(ApplicationStatus)


@strawberry.experimental.pydantic.input(
    model=ProfileInput, all_fields=True, name="ProfileUpdateInput"
)
class ProfileUpdateInput:
    locale: str


@strawberry.experimental.pydantic.input(
    model=Preferences, all_fields=True, name="SearchPreferencesInput"
)
class SearchPreferencesInput:
    modalities: list[str]
    timezone: str
    schedule: str


@strawberry.experimental.pydantic.input(model=JobFilters, all_fields=True, name="JobFilterInput")
class JobFilterInput:
    work_mode: str | None


@strawberry.experimental.pydantic.type(model=Compensation, all_fields=True)
class CompensationView:
    period: str | None


@strawberry.experimental.pydantic.type(model=ProfileData, all_fields=True)
class ProfileView:
    locale: str


@strawberry.experimental.pydantic.type(model=JobData, all_fields=True)
class JobView:
    work_mode: str
    trust: str
    verified_at: datetime | None


@strawberry.experimental.pydantic.type(model=RequirementAssessment, all_fields=True)
class RequirementAssessmentView:
    status: str


@strawberry.experimental.pydantic.type(model=MatchAssessmentData, all_fields=True)
class MatchAssessmentView:
    pass


@strawberry.experimental.pydantic.type(model=ResumeDiff, all_fields=True)
class ResumeDiffView:
    status: str


@strawberry.experimental.pydantic.type(model=ResumeVersionData, all_fields=True)
class ResumeVersionView:
    factual_qa: str
    text_qa: str
    visual_qa: str
    approval: str
    approved_at: datetime | None


@strawberry.experimental.pydantic.type(model=UsageEventData, all_fields=True)
class UsageView:
    pass


@strawberry.experimental.pydantic.type(model=Provenance, all_fields=True)
class ProvenanceView:
    collected_at: datetime | None
    verified_at: datetime | None


@strawberry.experimental.pydantic.type(model=EvidenceData, all_fields=True)
class EvidenceView:
    category: str


@strawberry.experimental.pydantic.type(model=PageText, all_fields=True)
class PageTextView:
    pass


@strawberry.experimental.pydantic.type(model=ResumeTemplateData, all_fields=True)
class TemplateView:
    mime_type: str
    source: str
    trust: str
    evidence_review: str


@strawberry.experimental.pydantic.type(model=WorkflowRunData)
class WorkflowView:
    state: str
    attempts: strawberry.auto
    last_error_code: strawberry.auto
    token_budget: strawberry.auto
    used_tokens: strawberry.auto
    result_version_ids: strawberry.auto
    lease_expires_at: datetime | None
    retry_after: datetime | None
    completed_at: datetime | None


@strawberry.experimental.pydantic.type(model=AgentRunData, all_fields=True)
class AgentView:
    state: str
    started_at: datetime
    completed_at: datetime | None


@strawberry.experimental.pydantic.type(model=ApplicationData, all_fields=True)
class ApplicationView:
    submitted_at: datetime | None


@strawberry.experimental.pydantic.type(model=MarketInsightData, all_fields=True)
class MarketView:
    period_start: datetime
    period_end: datetime


@strawberry.experimental.pydantic.type(model=Preferences, all_fields=True)
class PreferencesView:
    modalities: list[str]
    timezone: str
    schedule: str
