"""Unit tests for preference-driven proactive discovery in services/worker."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from career_worker import discovery as worker_discovery
from career_worker.client import Settings
from discovery.adapters.greenhouse import GreenhouseAdapter
from discovery.adapters.lever import LeverAdapter
from discovery.adapters.remotive import RemotiveAdapter
from discovery.models import (
    AdapterTelemetry,
    DeduplicationResult,
    RawJobPosting,
    VerificationResult,
    VerificationStatus,
    WorkMode,
)
from discovery.pipeline import PipelineRunReport


def _make_posting(
    *,
    job_id: str,
    title: str,
    source_id: str = "remotive",
    url: str | None = None,
    location: str = "Remote - Worldwide",
    work_mode: WorkMode = WorkMode.REMOTE,
) -> RawJobPosting:
    target_url = url or f"https://remotive.com/remote-jobs/{job_id}"
    return RawJobPosting(
        source_id=source_id,
        external_id=job_id,
        title=title,
        company="ExampleCo",
        location=location,
        work_mode=work_mode,
        url=target_url,
        canonical_url=target_url,
        description_text=f"Detailed description for {title} leading cloud delivery programs.",
        content_hash=f"hash-{job_id}-0000000000000000",
    )


def test_build_discovery_profile_and_adapters_include_remotive_and_configured_ats():
    prefs = {
        "roles": ["Technical Program Manager", "Delivery Manager"],
        "hybrid_city": "Niterói - RJ",
        "region": "BR",
        "modalities": ["remote", "hybrid"],
    }
    profile = worker_discovery.build_discovery_profile(prefs)
    assert profile.target_roles == ["Technical Program Manager", "Delivery Manager"]
    assert "Brazil" in profile.primary_regions
    assert "Niterói" in profile.hybrid_compatible_cities
    assert "linkedin.com" in profile.excluded_domains
    assert profile.primary_work_mode == WorkMode.REMOTE
    assert profile.secondary_work_mode == WorkMode.HYBRID

    settings = Settings(
        api_url="https://api.example.com",
        api_audience="https://api.example.com",
        audience="https://worker.example.com",
        max_jobs=5,
        greenhouse_boards=["gitlab"],
        lever_companies=["spotify"],
    )
    adapters = worker_discovery.build_discovery_adapters(settings, profile)
    assert any(isinstance(a, RemotiveAdapter) for a in adapters)
    assert any(isinstance(a, GreenhouseAdapter) for a in adapters)
    assert any(isinstance(a, LeverAdapter) for a in adapters)


def test_select_prioritized_jobs_filters_linkedin_and_prioritizes_target_roles():
    profile = worker_discovery.build_discovery_profile(
        {
            "roles": ["Technical Program Manager", "Delivery Manager"],
            "region": "BR",
            "modalities": ["remote", "hybrid"],
        }
    )
    postings = [
        _make_posting(
            job_id="li-1",
            title="Technical Program Manager",
            url="https://www.linkedin.com/jobs/view/1",
        ),
        _make_posting(job_id="irrel-1", title="Junior Sales Representative"),
        _make_posting(
            job_id="match-1", title="Senior Technical Program Manager", source_id="greenhouse"
        ),
        _make_posting(job_id="match-2", title="Agile Delivery Manager", source_id="remotive"),
    ]
    selected = worker_discovery.select_prioritized_jobs(postings, profile, limit=5)
    assert [j.external_id for j in selected] == ["match-1", "match-2"]


def test_select_prioritized_jobs_rejects_unrelated_roles_without_fallback():
    profile = worker_discovery.build_discovery_profile(
        {"roles": ["Quantum Program Director"], "region": "BR", "modalities": ["remote"]}
    )
    postings = [
        _make_posting(
            job_id="li-1", title="Engineering Manager", url="https://linkedin.com/jobs/1"
        ),
        _make_posting(job_id="irrel-1", title="Freelance Copywriter"),
        _make_posting(job_id="irrel-2", title="WordPress Theme & Plugin Developer"),
    ]
    selected = worker_discovery.select_prioritized_jobs(postings, profile, limit=5)
    assert selected == []


def test_discover_runs_preference_driven_pipeline_verifies_and_enqueues_match(monkeypatch):
    published_jobs: list[tuple[str, dict]] = []
    match_requests: list[str] = []

    class _FakeClient:
        def __init__(self):
            self.settings = Settings(
                api_url="https://api.example.com",
                api_audience="https://api.example.com",
                audience="https://worker.example.com",
                max_jobs=2,
                greenhouse_boards=["gitlab"],
                lever_companies=["spotify"],
            )
            self.event = {"operation": "search", "run_id": "run-1", "tenant_id": "t-1"}
            self.preferences = {
                "roles": ["Technical Program Manager", "Delivery Manager"],
                "region": "BR",
                "hybrid_city": "Niterói - RJ",
                "modalities": ["remote", "hybrid"],
            }
            self.heartbeats = 0

        def check_cancelled(self):
            return None

        def heartbeat(self):
            self.heartbeats += 1
            return {"data": {"state": "running"}}

        def json(self, method: str, path: str, **kwargs):
            if path.startswith("/internal/work/jobs/"):
                published_jobs.append((path, kwargs["json"]))
            elif path.startswith("/internal/work/match-request/"):
                match_requests.append(path)
            return {"ok": True}

    raw_jobs = [
        _make_posting(
            job_id="li-blocked",
            title="Technical Program Manager",
            url="https://www.linkedin.com/jobs/1",
        ),
        _make_posting(job_id="irrel-sales", title="Account Executive"),
        _make_posting(
            job_id="tpm-active", title="Senior Technical Program Manager", source_id="greenhouse"
        ),
        _make_posting(job_id="dm-closed", title="Delivery Manager", source_id="remotive"),
    ]

    class _FakePipeline:
        def __init__(self, adapters):
            self.adapters = adapters

        async def run(self, *, verify_urls=False, max_verify=None):
            assert verify_urls is False
            assert any(isinstance(a, RemotiveAdapter) for a in self.adapters)
            assert any(isinstance(a, GreenhouseAdapter) for a in self.adapters)
            assert any(isinstance(a, LeverAdapter) for a in self.adapters)
            return PipelineRunReport(
                jobs=raw_jobs,
                telemetry=[AdapterTelemetry(source_id="remotive", started_at=datetime.now(UTC))],
                deduplication=DeduplicationResult(canonical_jobs=raw_jobs),
            )

    class _FakeVerifier:
        async def verify_job(self, job: RawJobPosting):
            status = (
                VerificationStatus.ACTIVE
                if job.external_id == "tpm-active"
                else VerificationStatus.CLOSED
            )
            verified_at = datetime.now(UTC)
            updated = job.model_copy(
                update={"verification_status": status, "verified_at": verified_at}
            )
            res = VerificationResult(
                url=job.url,
                final_url=job.url,
                status=status,
                verified_at=verified_at,
                http_status=200,
                reason="stub",
            )
            return updated, res

    monkeypatch.setattr(worker_discovery, "DiscoveryPipeline", _FakePipeline)
    monkeypatch.setattr(worker_discovery, "VerificationEngine", _FakeVerifier)

    client = _FakeClient()
    asyncio.run(worker_discovery.discover(client))

    # Only the 2 target-role non-LinkedIn jobs were verified & published
    assert len(published_jobs) == 2
    titles = [payload["title"] for _, payload in published_jobs]
    assert titles == ["Senior Technical Program Manager", "Delivery Manager"]
    # Only the ACTIVE job triggered automatic match-request enqueueing
    assert len(match_requests) == 1
    assert client.heartbeats == 2


def test_brazil_eligibility_rejects_us_eu_only_and_accepts_brazil_latam_worldwide():
    profile = worker_discovery.build_discovery_profile(
        {"roles": ["Technical Program Manager"], "region": "BR", "modalities": ["remote", "hybrid"]}
    )

    rejected_locations = [
        ("United States (Remote)", WorkMode.REMOTE),
        ("US Only", WorkMode.REMOTE),
        ("San Francisco, CA", WorkMode.HYBRID),
        ("New York, NY", WorkMode.REMOTE),
        ("Europe Only", WorkMode.REMOTE),
        ("London, UK", WorkMode.REMOTE),
    ]
    for loc, mode in rejected_locations:
        job = _make_posting(
            job_id=f"rej-{loc}",
            title="Technical Program Manager",
            location=loc,
            work_mode=mode,
        )
        assert worker_discovery.is_brazil_eligible(job, profile) is False, f"Should reject: {loc}"

    accepted_locations = [
        ("Brazil", WorkMode.HYBRID),
        ("Rio de Janeiro, Brazil", WorkMode.HYBRID),
        ("Niterói, RJ", WorkMode.HYBRID),
        ("Remote - Worldwide", WorkMode.REMOTE),
        ("Remote - LATAM", WorkMode.REMOTE),
        ("Anywhere", WorkMode.REMOTE),
        ("Remote", WorkMode.REMOTE),
    ]
    for loc, mode in accepted_locations:
        job = _make_posting(
            job_id=f"acc-{loc}",
            title="Technical Program Manager",
            location=loc,
            work_mode=mode,
        )
        assert worker_discovery.is_brazil_eligible(job, profile) is True, f"Should accept: {loc}"


def test_work_mode_filtering_remote_only_vs_all_three():
    profile = worker_discovery.build_discovery_profile(
        {"roles": ["Technical Program Manager"], "region": "BR", "modalities": ["remote"]}
    )
    postings = [
        _make_posting(
            job_id="rem-1",
            title="Technical Program Manager",
            location="Remote - LATAM",
            work_mode=WorkMode.REMOTE,
        ),
        _make_posting(
            job_id="hyb-1",
            title="Technical Program Manager",
            location="Rio de Janeiro, Brazil",
            work_mode=WorkMode.HYBRID,
        ),
        _make_posting(
            job_id="ons-1",
            title="Technical Program Manager",
            location="São Paulo, Brazil",
            work_mode=WorkMode.ONSITE,
        ),
    ]

    remote_only = worker_discovery.select_prioritized_jobs(
        postings,
        profile,
        limit=10,
        allowed_work_modes=worker_discovery.parse_allowed_work_modes({"modalities": ["remote"]}),
    )
    assert [j.external_id for j in remote_only] == ["rem-1"]

    all_three = worker_discovery.select_prioritized_jobs(
        postings,
        profile,
        limit=10,
        allowed_work_modes=worker_discovery.parse_allowed_work_modes(
            {"modalities": ["remote", "hybrid", "on-site"]}
        ),
    )
    # All three work modes included, ranked Brazil-first (Rio/Niterói > São Paulo > LATAM)
    assert [j.external_id for j in all_three] == ["hyb-1", "ons-1", "rem-1"]


def test_brazil_first_ranking_and_full_board_scan_with_jobicy():
    from discovery.adapters.jobicy import JobicyAdapter

    prefs = {
        "roles": ["Technical Program Manager", "Delivery Manager"],
        "region": "BR",
        "hybrid_city": "Niterói - RJ",
        "modalities": ["remote", "hybrid"],
    }
    profile = worker_discovery.build_discovery_profile(prefs)
    settings = Settings(
        api_url="https://api.example.com",
        api_audience="https://api.example.com",
        audience="https://worker.example.com",
        max_jobs=5,
        greenhouse_boards=["stone"],
        lever_companies=["quintoandar"],
    )
    adapters = worker_discovery.build_discovery_adapters(settings, profile)
    assert any(isinstance(a, JobicyAdapter) for a in adapters)
    gh = next(a for a in adapters if isinstance(a, GreenhouseAdapter))
    lv = next(a for a in adapters if isinstance(a, LeverAdapter))
    assert gh.gh_config.limit == 250
    assert lv.lever_config.limit == 250

    # Brazil-first ranking: Niterói/RJ (tier 2) > São Paulo, Brazil (tier 1) > Worldwide (tier 0)
    postings = [
        _make_posting(
            job_id="intl-1",
            title="Senior Technical Program Manager",
            location="Remote - Worldwide",
            work_mode=WorkMode.REMOTE,
        ),
        _make_posting(
            job_id="sp-1",
            title="Senior Technical Program Manager",
            location="São Paulo, Brazil",
            work_mode=WorkMode.HYBRID,
        ),
        _make_posting(
            job_id="rj-1",
            title="Senior Technical Program Manager",
            location="Niterói, RJ - Brazil",
            work_mode=WorkMode.HYBRID,
        ),
    ]
    ranked = worker_discovery.select_prioritized_jobs(
        postings,
        profile,
        limit=5,
        allowed_work_modes={WorkMode.REMOTE, WorkMode.HYBRID},
    )
    assert [j.external_id for j in ranked] == ["rj-1", "sp-1", "intl-1"]
