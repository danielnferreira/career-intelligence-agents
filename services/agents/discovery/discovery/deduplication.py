"""Deterministic DeduplicationEngine: canonical URL, external ID, SHA-256 hash, and similarity."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .models import DeduplicationResult, DuplicateMatch, RawJobPosting

# Tracking query parameters stripped during canonical URL normalization.
TRACKING_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "gh_src",
        "ref",
        "ref_src",
        "source",
        "src",
        "fbclid",
        "gclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "trk",
        "trkinfo",
        "lever-origin",
        "lever-source",
        "lever-via",
        "ashby_jid_source",
        "s",
        "campaign",
        "medium",
    }
)


def canonicalize_url(url: str) -> str:
    """Normalize a job posting URL by stripping tracking params, fragments, and trailing slashes."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    netloc = (parsed.netloc or "").lower()
    # Strip default ports
    if scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]
    elif scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_params.sort(key=lambda item: (item[0].lower(), item[1]))
    query = urlencode(filtered_params)

    return urlunparse((scheme, netloc, path, "", query, ""))


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9\s]", " ", ascii_only.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def compute_content_hash(description_text: str, title: str = "", company: str = "") -> str:
    """Compute a deterministic SHA-256 hash of normalized job description content."""
    body = _normalize_text(description_text)
    if not body:
        body = _normalize_text(f"{company} {title}")
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def compute_job_similarity(a: RawJobPosting, b: RawJobPosting) -> float:
    """Compute weighted title + company + location similarity in [0.0, 1.0]."""
    title_a, title_b = _normalize_text(a.title), _normalize_text(b.title)
    comp_a, comp_b = _normalize_text(a.company), _normalize_text(b.company)
    loc_a, loc_b = _normalize_text(a.location), _normalize_text(b.location)

    if not comp_a or not comp_b or not title_a or not title_b:
        return 0.0

    comp_sim = SequenceMatcher(None, comp_a, comp_b).ratio()
    if comp_sim < 0.80:
        return comp_sim * 0.4

    title_sim = SequenceMatcher(None, title_a, title_b).ratio()
    if loc_a and loc_b:
        loc_sim = SequenceMatcher(None, loc_a, loc_b).ratio()
        return round(0.55 * title_sim + 0.30 * comp_sim + 0.15 * loc_sim, 4)
    return round(0.65 * title_sim + 0.35 * comp_sim, 4)


class DeduplicationEngine:
    """Deduplicates normalized job postings across sources while preserving provenance."""

    def __init__(self, *, similarity_threshold: float = 0.88) -> None:
        if not (0.5 <= similarity_threshold <= 1.0):
            raise ValueError("similarity_threshold must be between 0.5 and 1.0.")
        self.similarity_threshold = similarity_threshold

    def deduplicate(self, postings: list[RawJobPosting]) -> DeduplicationResult:
        canonical_jobs: list[RawJobPosting] = []
        duplicate_matches: list[DuplicateMatch] = []

        by_canonical_url: dict[str, int] = {}
        by_external_id: dict[tuple[str, str], int] = {}
        by_content_hash: dict[str, int] = {}

        for raw in postings:
            job = raw.model_copy(deep=True)
            if not job.canonical_url:
                job.canonical_url = canonicalize_url(job.url)
            if not job.content_hash:
                job.content_hash = compute_content_hash(
                    job.description_text, title=job.title, company=job.company
                )
            if job.source_id not in job.merged_sources:
                job.merged_sources.append(job.source_id)

            match_idx: int | None = None
            match_reason = ""
            similarity = 1.0

            ext_key = (job.source_id, job.external_id)
            if ext_key in by_external_id:
                match_idx = by_external_id[ext_key]
                match_reason = "external_id"
            elif job.canonical_url and job.canonical_url in by_canonical_url:
                match_idx = by_canonical_url[job.canonical_url]
                match_reason = "canonical_url"
            elif job.description_text.strip() and job.content_hash in by_content_hash:
                candidate_idx = by_content_hash[job.content_hash]
                # Require matching company when merging purely on content hash
                if _normalize_text(canonical_jobs[candidate_idx].company) == _normalize_text(
                    job.company
                ):
                    match_idx = candidate_idx
                    match_reason = "content_hash"

            if match_idx is None:
                best_sim = 0.0
                best_idx: int | None = None
                for idx, existing in enumerate(canonical_jobs):
                    sim = compute_job_similarity(existing, job)
                    if sim >= self.similarity_threshold and sim > best_sim:
                        best_sim = sim
                        best_idx = idx
                if best_idx is not None:
                    match_idx = best_idx
                    match_reason = "title_company_location"
                    similarity = best_sim

            if match_idx is not None:
                primary = canonical_jobs[match_idx]
                self._merge_provenance(primary, job)
                duplicate_matches.append(
                    DuplicateMatch(
                        canonical_key=primary.canonical_url
                        or f"{primary.source_id}:{primary.external_id}",
                        duplicate_source_id=job.source_id,
                        duplicate_external_id=job.external_id,
                        duplicate_url=job.url,
                        match_reason=match_reason,
                        similarity_score=similarity,
                    )
                )
            else:
                new_idx = len(canonical_jobs)
                canonical_jobs.append(job)
                by_external_id[ext_key] = new_idx
                if job.canonical_url:
                    by_canonical_url[job.canonical_url] = new_idx
                if job.description_text.strip():
                    by_content_hash[job.content_hash] = new_idx

        return DeduplicationResult(
            canonical_jobs=canonical_jobs,
            duplicates_merged=len(duplicate_matches),
            duplicate_matches=duplicate_matches,
        )

    @staticmethod
    def _merge_provenance(primary: RawJobPosting, duplicate: RawJobPosting) -> None:
        if duplicate.source_id not in primary.merged_sources:
            primary.merged_sources.append(duplicate.source_id)
        if duplicate.url != primary.url and duplicate.url not in primary.alternate_urls:
            primary.alternate_urls.append(duplicate.url)
        # Enrich missing optional fields without inventing data
        if primary.compensation is None and duplicate.compensation is not None:
            primary.compensation = duplicate.compensation
            primary.missing_compensation = False
        if primary.posted_at is None and duplicate.posted_at is not None:
            primary.posted_at = duplicate.posted_at
        if not primary.description_text and duplicate.description_text:
            primary.description_text = duplicate.description_text
            primary.description_raw = duplicate.description_raw
            primary.content_hash = duplicate.content_hash
