"""Live network smoke tests against authorized public ATS APIs (Greenhouse & Lever).

Verifies end-to-end: real fetch -> normalization -> deduplication -> live URL verification.
"""

from __future__ import annotations

from datetime import UTC

import pytest
from discovery import (
    DeduplicationEngine,
    DiscoveryPipeline,
    GreenhouseAdapter,
    GreenhouseConfig,
    LeverAdapter,
    LeverConfig,
    VerificationEngine,
    VerificationStatus,
)


@pytest.mark.live
async def test_live_greenhouse_and_lever_fetch_normalize_dedup_and_verify() -> None:
    gh_adapter = GreenhouseAdapter(
        GreenhouseConfig(board_token="gitlab", company_display_name="GitLab", limit=3)  # noqa: S106 - public ATS board identifier, not a password.
    )
    lever_adapter = LeverAdapter(
        LeverConfig(company_slug="spotify", company_display_name="Spotify", limit=3)
    )

    pipeline = DiscoveryPipeline(
        adapters=[gh_adapter, lever_adapter],
        dedup_engine=DeduplicationEngine(),
        verification_engine=VerificationEngine(),
    )
    report = await pipeline.run(verify_urls=True, max_verify=2)

    assert report.source_errors == {}, f"Unexpected live API errors: {report.source_errors}"
    assert len(report.telemetry) == 2
    assert all(t.http_status == 200 and t.normalized_count > 0 for t in report.telemetry)
    assert len(report.jobs) >= 2

    sources_seen = {job.source_id for job in report.jobs}
    assert "greenhouse:gitlab" in sources_seen
    assert "lever:spotify" in sources_seen

    # Confirm deduplication works on real live records when a tracking-param duplicate is added
    first_job = report.jobs[0]
    dup_with_tracking = first_job.model_copy(
        update={
            "source_id": "secondary_feed",
            "external_id": "dup-live-1",
            "url": f"{first_job.url}?utm_source=test&gh_src=smoke",
            "canonical_url": "",
        }
    )
    dedup_check = DeduplicationEngine().deduplicate([first_job, dup_with_tracking])
    assert len(dedup_check.canonical_jobs) == 1
    assert dedup_check.duplicates_merged == 1

    # Confirm live URL verification recorded UTC timestamp and real HTTP inspection
    assert len(report.verifications) >= 1
    for ver in report.verifications:
        assert ver.verified_at.tzinfo == UTC
        assert ver.status in (
            VerificationStatus.ACTIVE,
            VerificationStatus.CLOSED,
            VerificationStatus.UNKNOWN,
        )
    assert any(v.status == VerificationStatus.ACTIVE for v in report.verifications)
