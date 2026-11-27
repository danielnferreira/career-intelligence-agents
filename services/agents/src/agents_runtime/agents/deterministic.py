"""Deterministic processing functions (URL canonicalization, hashing, dedup, scoring, aggregation).

NEVER invokes an LLM for deterministic tasks.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from agents_runtime.schemas.evidence import ProfileEvidenceBase
from agents_runtime.schemas.jobs import (
    JobIntelligence,
    JobPosting,
    VerificationStatus,
    VerifiedJob,
)
from agents_runtime.schemas.matching import (
    MatchReport,
    RequirementAssessment,
    RequirementStatus,
)
from agents_runtime.schemas.workflow import MarketIntelligenceReport

_TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "gh_src",
        "gh_jid",
        "ref",
        "source",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
    }
)

_CLOSED_JOB_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pt_vaga_encerrada", re.compile(r"\bvaga\s+(encerrada|fechada|expirada|pausada)\b", re.I)),
    ("pt_posicao_preenchida", re.compile(r"\bposi[cç][aã]o\s+(preenchida|fechada)\b", re.I)),
    ("pt_nao_aceita", re.compile(r"\bn[aã]o\s+est[aá]\s+mais\s+aceitando\s+candidaturas\b", re.I)),
    ("en_no_longer_accepting", re.compile(r"\bno\s+longer\s+accepting\s+applications\b", re.I)),
    (
        "en_position_filled",
        re.compile(r"\b(position|role|job)\s+(has\s+been\s+)?(filled|closed|expired)\b", re.I),
    ),
    ("en_job_not_found", re.compile(r"\b(job\s+not\s+found|listing\s+has\s+expired)\b", re.I)),
)


def canonicalize_url(url: str) -> str:
    """Normalize a job URL by lowercasing scheme/host, stripping tracking params and fragments."""
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or "/"
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    filtered_query.sort()
    return urlunparse((scheme, netloc, path, "", urlencode(filtered_query), ""))


def compute_content_hash(title: str, company: str, description_text: str) -> str:
    """Compute deterministic SHA-256 content hash for deduplication."""
    normalized = " ".join(f"{title} {company} {description_text}".lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def detect_closed_signals(text: str) -> list[str]:
    """Detect closed/expired job markers in PT and EN (never rely on HTTP 200 alone)."""
    if not text:
        return []
    return [name for name, pattern in _CLOSED_JOB_PATTERNS if pattern.search(text)]


def verify_and_deduplicate_jobs(raw_jobs: list[JobPosting]) -> list[VerifiedJob]:
    """Deterministically verify status signals and deduplicate job postings."""
    seen_canonical_urls: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    seen_external_ids: dict[tuple[str, str], str] = {}
    verified: list[VerifiedJob] = []

    for job in raw_jobs:
        canon_url = canonicalize_url(job.canonical_url or job.url)
        content_hash = compute_content_hash(job.title, job.company, job.description_text)
        closed_signals = detect_closed_signals(job.description_text)

        http_status = job.raw_metadata.get("http_status")
        if closed_signals or (isinstance(http_status, int) and http_status in {404, 410}):
            status = VerificationStatus.CLOSED
        elif job.description_text.strip():
            status = VerificationStatus.ACTIVE
        else:
            status = VerificationStatus.UNKNOWN

        dedup_key = f"{job.source_id}:{job.external_id}" if job.external_id else canon_url
        duplicate_of: str | None = None
        if job.external_id and (job.source_id, job.external_id) in seen_external_ids:
            duplicate_of = seen_external_ids[(job.source_id, job.external_id)]
        elif canon_url in seen_canonical_urls:
            duplicate_of = seen_canonical_urls[canon_url]
        elif content_hash in seen_hashes:
            duplicate_of = seen_hashes[content_hash]

        is_duplicate = duplicate_of is not None
        if not is_duplicate:
            seen_canonical_urls[canon_url] = job.job_id
            seen_hashes[content_hash] = job.job_id
            if job.external_id:
                seen_external_ids[(job.source_id, job.external_id)] = job.job_id

        verified.append(
            VerifiedJob(
                posting=job,
                verification_status=status,
                verified_at=datetime.now(UTC),
                http_status=http_status if isinstance(http_status, int) else None,
                closed_signals=closed_signals,
                canonical_url=canon_url,
                content_hash=content_hash,
                dedup_key=dedup_key,
                is_duplicate=is_duplicate,
                duplicate_of=duplicate_of,
            )
        )
    return verified


def compute_weighted_match_report(
    *,
    job_id: str,
    tenant_id: str,
    assessments: list[RequirementAssessment],
    min_fit_threshold: float = 80.0,
) -> MatchReport:
    """Compute explainable weighted fit_score (0-100) and separate confidence (0-1).

    Never uses protected attributes. Never claims ATS approval guarantee or hiring probability.
    """
    if not assessments:
        return MatchReport(
            job_id=job_id,
            tenant_id=tenant_id,
            fit_score=0.0,
            confidence=0.0,
            assessments=[],
            strengths=[],
            gaps=["No structured job requirements could be extracted."],
            meets_threshold=False,
            min_fit_threshold=min_fit_threshold,
        )

    total_weight = sum(a.weight for a in assessments)
    weighted_sum = sum(a.weight * a.score for a in assessments)
    fit_score = round((weighted_sum / total_weight) * 100.0, 2) if total_weight > 0 else 0.0

    # Confidence is strictly separate from fit_score:
    # measures how much of the weighted requirements had known status + cited evidence.
    known_weight = sum(a.weight for a in assessments if a.status != RequirementStatus.UNKNOWN)
    evidence_grounded_weight = sum(
        a.weight for a in assessments if a.status == RequirementStatus.UNMET or bool(a.evidence_ids)
    )
    known_ratio = known_weight / total_weight if total_weight > 0 else 0.0
    evidence_ratio = evidence_grounded_weight / total_weight if total_weight > 0 else 0.0
    confidence = round(0.6 * known_ratio + 0.4 * evidence_ratio, 3)

    strengths = [
        f"{a.requirement} ({a.status.value}, evidence: {', '.join(a.evidence_ids)})"
        for a in assessments
        if a.status == RequirementStatus.MET
    ]
    gaps = [
        f"{a.requirement} ({a.status.value})" + (f" — {a.gap_action}" if a.gap_action else "")
        for a in assessments
        if a.status
        in {RequirementStatus.UNMET, RequirementStatus.PARTIAL, RequirementStatus.UNKNOWN}
    ]

    return MatchReport(
        job_id=job_id,
        tenant_id=tenant_id,
        fit_score=fit_score,
        confidence=confidence,
        assessments=assessments,
        strengths=strengths,
        gaps=gaps,
        meets_threshold=fit_score >= min_fit_threshold,
        min_fit_threshold=min_fit_threshold,
    )


def select_base_cv(
    profile: ProfileEvidenceBase,
    job_intel: JobIntelligence,
) -> tuple[str, Literal["pt", "en"], str]:
    """Deterministically select immutable PT or EN base CV based on job language."""
    if job_intel.language == "pt" and profile.base_cv_pt_id:
        return profile.base_cv_pt_id, "pt", profile.base_cv_pt_filename
    if profile.base_cv_en_id:
        return profile.base_cv_en_id, "en", profile.base_cv_en_filename
    if profile.base_cv_pt_id:
        return profile.base_cv_pt_id, "pt", profile.base_cv_pt_filename
    raise ValueError("ProfileEvidenceBase has neither base_cv_pt_id nor base_cv_en_id configured.")


def aggregate_market_intelligence(
    *,
    tenant_id: str,
    verified_jobs: list[VerifiedJob],
    job_intelligence: dict[str, JobIntelligence],
    match_reports: dict[str, MatchReport],
    min_fit_threshold: float,
) -> MarketIntelligenceReport:
    """Aggregate real observed job-market metrics with explicit sample size and limitations."""
    now = datetime.now(UTC)
    non_dup = [j for j in verified_jobs if not j.is_duplicate]
    active = [j for j in non_dup if j.verification_status == VerificationStatus.ACTIVE]
    sources = sorted({j.posting.source_id for j in non_dup})

    fetched_times = [j.posting.fetched_at for j in non_dup]
    period_start = min(fetched_times) if fetched_times else now
    period_end = max(fetched_times) if fetched_times else now

    skill_counts: Counter[str] = Counter()
    for intel in job_intelligence.values():
        for skill in intel.required_skills:
            skill_counts[skill.strip().lower()] += 1

    gap_counts: Counter[str] = Counter()
    scores: list[float] = []
    above_threshold = 0
    for report in match_reports.values():
        scores.append(report.fit_score)
        if report.fit_score >= min_fit_threshold:
            above_threshold += 1
        for assessment in report.assessments:
            if assessment.status in {RequirementStatus.UNMET, RequirementStatus.PARTIAL}:
                gap_counts[assessment.requirement.strip().lower()] += 1

    work_modes: Counter[str] = Counter(j.posting.work_mode.value for j in active)
    disclosed_salary = sum(
        1 for j in active if j.posting.salary_min is not None or j.posting.salary_max is not None
    )
    salary_rate = round(disclosed_salary / len(active), 3) if active else 0.0
    avg_fit = round(sum(scores) / len(scores), 2) if scores else None

    limitations: list[str] = [
        "Metrics reflect only authorized public sources fetched in this run (LinkedIn excluded).",
        "Salary disclosure is reported only when explicitly stated in the posting; never inferred.",
    ]
    if len(active) < 5:
        limitations.append(
            f"Small sample size ({len(active)} active jobs): directional signal only, not market census."
        )

    return MarketIntelligenceReport(
        tenant_id=tenant_id,
        period_start=period_start,
        period_end=period_end,
        sources=sources,
        sample_size=len(non_dup),
        active_jobs_count=len(active),
        above_threshold_count=above_threshold,
        top_required_skills=skill_counts.most_common(10),
        top_missing_gaps=gap_counts.most_common(10),
        work_mode_distribution=dict(work_modes),
        average_fit_score=avg_fit,
        salary_disclosure_rate=salary_rate,
        limitations=limitations,
    )
