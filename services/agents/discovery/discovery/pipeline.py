"""High-level DiscoveryPipeline orchestrating adapters, deduplication, and verification."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .adapters.base import JobSourceAdapter
from .deduplication import DeduplicationEngine
from .models import AdapterTelemetry, DeduplicationResult, RawJobPosting, VerificationResult
from .verification import VerificationEngine


class PipelineRunReport(BaseModel):
    """Aggregated result of a multi-source discovery run."""

    model_config = ConfigDict(extra="forbid")

    jobs: list[RawJobPosting]
    telemetry: list[AdapterTelemetry] = Field(default_factory=list)
    deduplication: DeduplicationResult
    verifications: list[VerificationResult] = Field(default_factory=list)
    source_errors: dict[str, str] = Field(default_factory=dict)


class DiscoveryPipeline:
    """Runs multiple authorized adapters, deduplicates, and optionally verifies job URLs."""

    def __init__(
        self,
        adapters: list[JobSourceAdapter],
        *,
        dedup_engine: DeduplicationEngine | None = None,
        verification_engine: VerificationEngine | None = None,
    ) -> None:
        self.adapters = adapters
        self.dedup_engine = dedup_engine or DeduplicationEngine()
        self.verification_engine = verification_engine or VerificationEngine()

    async def run(
        self,
        *,
        verify_urls: bool = False,
        max_verify: int | None = None,
    ) -> PipelineRunReport:
        all_postings: list[RawJobPosting] = []
        telemetries: list[AdapterTelemetry] = []
        source_errors: dict[str, str] = {}

        for adapter in self.adapters:
            try:
                postings, tel = await adapter.fetch_and_normalize()
                all_postings.extend(postings)
                telemetries.append(tel)
            except Exception as exc:
                source_errors[adapter.source_id] = str(exc)

        dedup_res = self.dedup_engine.deduplicate(all_postings)
        canonical_jobs = dedup_res.canonical_jobs
        verifications: list[VerificationResult] = []

        if verify_urls:
            updated_jobs: list[RawJobPosting] = []
            for idx, job in enumerate(canonical_jobs):
                if max_verify is not None and idx >= max_verify:
                    updated_jobs.append(job)
                    continue
                verified_job, ver_res = await self.verification_engine.verify_job(job)
                updated_jobs.append(verified_job)
                verifications.append(ver_res)
            canonical_jobs = updated_jobs

        return PipelineRunReport(
            jobs=canonical_jobs,
            telemetry=telemetries,
            deduplication=dedup_res,
            verifications=verifications,
            source_errors=source_errors,
        )
