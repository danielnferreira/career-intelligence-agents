"""Public Pydantic v2 schemas for Agentes de Vagas orchestration runtime."""

from agents_runtime.schemas.cv import (
    ATSOptimizationReport,
    CVPatch,
    CVPatchItem,
    CVPatchOperation,
    FactQAFinding,
    FactQAReport,
    FactQAVerdict,
)
from agents_runtime.schemas.evidence import (
    EvidenceCategory,
    EvidenceItem,
    ProfileEvidenceBase,
)
from agents_runtime.schemas.jobs import (
    JobIntelligence,
    JobPosting,
    JobSourceAdapterProtocol,
    VerificationStatus,
    VerifiedJob,
    WorkMode,
)
from agents_runtime.schemas.matching import (
    MatchReport,
    RequirementAssessment,
    RequirementStatus,
)
from agents_runtime.schemas.workflow import (
    MarketIntelligenceReport,
    UsageTelemetry,
    WorkflowState,
    WorkflowStatus,
)

__all__ = [
    "ATSOptimizationReport",
    "CVPatch",
    "CVPatchItem",
    "CVPatchOperation",
    "EvidenceCategory",
    "EvidenceItem",
    "FactQAFinding",
    "FactQAReport",
    "FactQAVerdict",
    "JobIntelligence",
    "JobPosting",
    "JobSourceAdapterProtocol",
    "MarketIntelligenceReport",
    "MatchReport",
    "ProfileEvidenceBase",
    "RequirementAssessment",
    "RequirementStatus",
    "UsageTelemetry",
    "VerificationStatus",
    "VerifiedJob",
    "WorkMode",
    "WorkflowState",
    "WorkflowStatus",
]
