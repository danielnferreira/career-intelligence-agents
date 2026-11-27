"""Unit tests for DeduplicationEngine."""

from __future__ import annotations

from discovery.deduplication import (
    DeduplicationEngine,
    canonicalize_url,
    compute_content_hash,
)
from discovery.models import CompensationInfo, RawJobPosting, WorkMode


def test_canonicalize_url_strips_tracking_params_and_normalizes() -> None:
    u1 = "HTTPS://Boards.Greenhouse.io:443/acme/jobs/42/?utm_source=email&gh_src=abc123&ref=partner#apply"
    u2 = "https://boards.greenhouse.io/acme/jobs/42?utm_medium=social&fbclid=xyz"
    assert canonicalize_url(u1) == "https://boards.greenhouse.io/acme/jobs/42"
    assert canonicalize_url(u1) == canonicalize_url(u2)


def test_dedup_by_canonical_url_merges_provenance_and_richer_fields() -> None:
    p1 = RawJobPosting(
        source_id="gh_acme",
        external_id="42",
        title="Senior IT Project Manager",
        company="Acme",
        location="Remote - Brazil",
        work_mode=WorkMode.REMOTE,
        url="https://boards.greenhouse.io/acme/jobs/42?utm_source=board",
        description_text="",
    )
    p2 = RawJobPosting(
        source_id="remotive_pm",
        external_id="rem-99",
        title="Senior IT Project Manager",
        company="Acme",
        location="Remote - Brazil",
        work_mode=WorkMode.REMOTE,
        url="https://boards.greenhouse.io/acme/jobs/42?gh_src=xyz&ref=agg",
        description_text="Much richer full job description with responsibilities and requirements for enterprise delivery.",
        compensation=CompensationInfo(
            raw_text="R$ 25.000 - R$ 30.000 / mês",
            currency="BRL",
            min_amount=25000,
            max_amount=30000,
            period="month",
        ),
        missing_compensation=False,
    )

    result = DeduplicationEngine().deduplicate([p1, p2])
    assert len(result.canonical_jobs) == 1
    assert result.duplicates_merged == 1
    assert result.duplicate_matches[0].match_reason == "canonical_url"

    merged = result.canonical_jobs[0]
    assert set(merged.merged_sources) == {"gh_acme", "remotive_pm"}
    assert merged.compensation is not None
    assert merged.compensation.min_amount == 25000
    assert merged.missing_compensation is False
    assert "Much richer" in merged.description_text


def test_dedup_by_content_hash_across_different_urls() -> None:
    long_desc = (
        "We are looking for a Technical Program Manager to lead AI platform delivery across Brazil and LATAM. "
        "Responsibilities include executive governance, cross-team risk management, and stakeholder alignment."
    )
    assert len(compute_content_hash(long_desc)) == 64

    p1 = RawJobPosting(
        source_id="gh_acme",
        external_id="101",
        title="Technical Program Manager",
        company="Acme Corp",
        location="Brazil - Remote",
        url="https://boards.greenhouse.io/acme/jobs/101",
        description_text=long_desc,
    )
    p2 = RawJobPosting(
        source_id="manual_import",
        external_id="man-101",
        title="Technical Program Manager (AI)",
        company="Acme Corp",
        location="Remote",
        url="https://careers.acme.com/positions/tpm-ai",
        description_text=long_desc,
    )

    result = DeduplicationEngine().deduplicate([p1, p2])
    assert len(result.canonical_jobs) == 1
    assert result.duplicates_merged == 1
    assert result.duplicate_matches[0].match_reason == "content_hash"


def test_dedup_by_fuzzy_similarity_and_not_different_companies() -> None:
    p1 = RawJobPosting(
        source_id="gh_acme",
        external_id="201",
        title="Senior IT Project Manager",
        company="Acme Technologies",
        location="Niterói, RJ - Hybrid",
        url="https://boards.greenhouse.io/acme/jobs/201",
        description_text="Desc A unique content for board A.",
    )
    p2 = RawJobPosting(
        source_id="lever_acme",
        external_id="202",
        title="Senior IT Project Manager",
        company="Acme Technologies",
        location="Niteroi, RJ (Hybrid)",
        url="https://jobs.lever.co/acme/201",
        description_text="Desc B unique content for board B.",
    )
    p3 = RawJobPosting(
        source_id="gh_other",
        external_id="203",
        title="Senior IT Project Manager",
        company="Different Company Ltda",
        location="Niterói, RJ - Hybrid",
        url="https://boards.greenhouse.io/other/jobs/201",
        description_text="Desc C unique content for other company.",
    )

    result = DeduplicationEngine().deduplicate([p1, p2, p3])
    assert len(result.canonical_jobs) == 2
    assert result.duplicates_merged == 1
    assert result.duplicate_matches[0].match_reason == "title_company_location"
