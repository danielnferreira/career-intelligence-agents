"""Authorized job discovery package for Agentes de Vagas."""

from .adapters import (
    AdapterConfig,
    AdapterFetchError,
    GreenhouseAdapter,
    GreenhouseConfig,
    JobSourceAdapter,
    LeverAdapter,
    LeverConfig,
    ManualImportAdapter,
    ManualJobInput,
    RemotiveAdapter,
    RemotiveConfig,
)
from .deduplication import (
    DeduplicationEngine,
    canonicalize_url,
    compute_content_hash,
    compute_job_similarity,
)
from .models import (
    AdapterTelemetry,
    CompensationInfo,
    DeduplicationResult,
    DuplicateMatch,
    RawJobPosting,
    VerificationResult,
    VerificationStatus,
    WorkMode,
)
from .pipeline import DiscoveryPipeline, PipelineRunReport
from .profile import (
    DiscoveryProfileConfig,
    ScheduleConfig,
    matches_target_role,
    matches_work_mode_and_region,
)
from .rate_limit import RateLimiter
from .security import (
    EXCLUDED_AUTOMATED_DOMAINS,
    ComplianceError,
    SSRFError,
    SSRFGuard,
    enforce_not_excluded_domain,
    is_excluded_domain,
    is_ip_blocked,
)
from .verification import VerificationEngine, classify_content

__all__ = [
    "AdapterConfig",
    "AdapterFetchError",
    "AdapterTelemetry",
    "CompensationInfo",
    "ComplianceError",
    "DeduplicationEngine",
    "DeduplicationResult",
    "DiscoveryPipeline",
    "DiscoveryProfileConfig",
    "DuplicateMatch",
    "EXCLUDED_AUTOMATED_DOMAINS",
    "GreenhouseAdapter",
    "GreenhouseConfig",
    "JobSourceAdapter",
    "LeverAdapter",
    "LeverConfig",
    "ManualImportAdapter",
    "ManualJobInput",
    "PipelineRunReport",
    "RateLimiter",
    "RawJobPosting",
    "RemotiveAdapter",
    "RemotiveConfig",
    "SSRFError",
    "SSRFGuard",
    "ScheduleConfig",
    "VerificationEngine",
    "VerificationResult",
    "VerificationStatus",
    "WorkMode",
    "canonicalize_url",
    "classify_content",
    "compute_content_hash",
    "compute_job_similarity",
    "enforce_not_excluded_domain",
    "is_excluded_domain",
    "is_ip_blocked",
    "matches_target_role",
    "matches_work_mode_and_region",
]
