"""Tests for exact official filename allowlist, QA gating, tenant isolation, and zero-overwrite storage."""

from __future__ import annotations

from pathlib import Path

import pytest

from documents_service.models import DocumentQAReport, TextQAResult, VisualQAResult
from documents_service.storage import (
    ArtifactAlreadyExistsError,
    InMemoryStorageAdapter,
    InvalidFilenameError,
    InvalidStoragePathError,
    LocalTempStorageAdapter,
    QAGateFailedError,
    TenantAccessError,
    build_content_disposition,
    build_resume_object_path,
    validate_official_filename,
)

OFFICIAL_EN = "CV_Alex_Rivera_2026_EN.pdf"
OFFICIAL_PT = "CV_Alex_Rivera_2026_PT.pdf"


def _passing_qa() -> DocumentQAReport:
    return DocumentQAReport(
        passed=True,
        text_qa=TextQAResult(
            passed=True, selectable_text_chars=5000, pages_with_text=4, total_pages=4
        ),
        visual_qa=VisualQAResult(
            passed=True, page_count=4, expected_page_count=4, page_count_matches=True
        ),
    )


def _failing_visual_qa() -> DocumentQAReport:
    return DocumentQAReport(
        passed=False,
        text_qa=TextQAResult(
            passed=True, selectable_text_chars=5000, pages_with_text=4, total_pages=4
        ),
        visual_qa=VisualQAResult(
            passed=False,
            page_count=5,
            expected_page_count=4,
            page_count_matches=False,
            blank_pages=[5],
        ),
    )


def test_content_disposition_enforces_exact_official_filename_and_allowlist() -> None:
    header = build_content_disposition(OFFICIAL_EN, OFFICIAL_EN)
    assert header == f"attachment; filename=\"{OFFICIAL_EN}\"; filename*=UTF-8''{OFFICIAL_EN}"

    # Reject any company, role, date, UUID, version suffix, or Unicode lookalike
    disallowed = [
        "CV_Alex_Rivera_2026_EN_CompanyA.pdf",
        "CV_Alex_Rivera_2026_EN_PM.pdf",
        "CV_Alex_Rivera_2026_EN_v2.pdf",
        "CV_Alex_Rivera_2026_EN-v1.pdf",
        "CV_Alex_Rivera_2026_EN_2026-04-01.pdf",
        "CV_Alex_Rivera_2026_EN_550e8400-e29b-41d4-a716-446655440000.pdf",
        "../CV_Alex_Rivera_2026_EN.pdf",
        "\u0421V_Alex_Rivera_2026_EN.pdf",  # Cyrillic 'С' Unicode lookalike
        OFFICIAL_PT,  # Wrong language relative to configured EN filename
    ]
    for bad in disallowed:
        with pytest.raises(InvalidFilenameError):
            validate_official_filename(bad, OFFICIAL_EN)
        with pytest.raises(InvalidFilenameError):
            build_content_disposition(bad, OFFICIAL_EN)

    # Also reject suffixed company names EVEN IF passed as configured_official_filename (Fix #1)
    for bad_config in [
        "CV_Alex_Rivera_2026_PT_Google.pdf",
        "CV_X_Google.pdf",
        "CV_Alex_Rivera_2026_EN_v2.pdf",
    ]:
        with pytest.raises(InvalidFilenameError):
            validate_official_filename(bad_config, bad_config)


def test_object_path_structure_and_traversal_protection() -> None:
    path = build_resume_object_path(
        tenant_id="tenant-alpha",
        job_id="job-company-a",
        version_id="ver-001",
        official_filename=OFFICIAL_EN,
        configured_official_filename=OFFICIAL_EN,
    )
    assert path == f"tenants/tenant-alpha/jobs/job-company-a/resumes/ver-001/{OFFICIAL_EN}"

    with pytest.raises(InvalidStoragePathError):
        build_resume_object_path(
            tenant_id="../evil",
            job_id="job-1",
            version_id="ver-1",
            official_filename=OFFICIAL_EN,
            configured_official_filename=OFFICIAL_EN,
        )


def test_qa_failure_blocks_persistence_and_leaves_bucket_empty() -> None:
    store = InMemoryStorageAdapter()
    pdf_bytes = b"%PDF-1.7\n% Failing QA\n" + (b"X" * 600)

    with pytest.raises(QAGateFailedError):
        store.save_resume(
            tenant_id="tenant-01",
            job_id="job-company-a",
            version_id="ver-1",
            official_filename=OFFICIAL_EN,
            configured_official_filename=OFFICIAL_EN,
            pdf_bytes=pdf_bytes,
            qa_report=_failing_visual_qa(),
        )
    assert store.list_paths() == []


def test_two_companies_identical_download_filename_never_overwrite_and_enforce_tenant_isolation() -> (
    None
):
    store = InMemoryStorageAdapter()
    pdf_company_a = b"%PDF-1.7\n% Tailored for Company A\n" + (b"A" * 600)
    pdf_company_b = b"%PDF-1.7\n% Tailored for Company B\n" + (b"B" * 600)

    art_a = store.save_resume(
        tenant_id="tenant-01",
        job_id="job-company-a",
        version_id="ver-1",
        official_filename=OFFICIAL_EN,
        configured_official_filename=OFFICIAL_EN,
        pdf_bytes=pdf_company_a,
        qa_report=_passing_qa(),
    )
    art_b = store.save_resume(
        tenant_id="tenant-01",
        job_id="job-company-b",
        version_id="ver-1",
        official_filename=OFFICIAL_EN,
        configured_official_filename=OFFICIAL_EN,
        pdf_bytes=pdf_company_b,
        qa_report=_passing_qa(),
    )

    # Identical external download filename & Content-Disposition
    assert art_a.official_filename == OFFICIAL_EN
    assert art_b.official_filename == OFFICIAL_EN
    assert art_a.content_disposition == art_b.content_disposition

    # Independent storage paths & independent payloads (zero overwrite)
    assert art_a.object_path != art_b.object_path
    assert art_a.sha256 != art_b.sha256
    assert store.get_bytes(art_a.object_path, tenant_id="tenant-01") == pdf_company_a
    assert store.get_bytes(art_b.object_path, tenant_id="tenant-01") == pdf_company_b

    # Signed URL works for owning tenant within <=900s TTL
    url = store.generate_download_url(art_a, tenant_id="tenant-01", expiration_seconds=600)
    assert "generation=1" in url

    # Signed URL > 900s rejected
    with pytest.raises(ValueError, match="900"):
        store.generate_download_url(art_a, tenant_id="tenant-01", expiration_seconds=3600)

    # Cross-tenant negative tests (Fix #5)
    with pytest.raises(TenantAccessError):
        store.get_bytes(art_a.object_path, tenant_id="tenant-attacker")
    with pytest.raises(TenantAccessError):
        store.generate_download_url(art_a, tenant_id="tenant-attacker")

    # Immutability: attempting to overwrite same (tenant, job, version) fails
    with pytest.raises(ArtifactAlreadyExistsError):
        store.save_resume(
            tenant_id="tenant-01",
            job_id="job-company-a",
            version_id="ver-1",
            official_filename=OFFICIAL_EN,
            configured_official_filename=OFFICIAL_EN,
            pdf_bytes=pdf_company_b,
            qa_report=_passing_qa(),
        )


def test_two_companies_identical_download_filename_never_overwrite_local_temp(
    tmp_path: Path,
) -> None:
    store = LocalTempStorageAdapter(tmp_path / "private_bucket")
    pdf_a = b"%PDF-1.7\n% Company A\n" + (b"1" * 600)
    pdf_b = b"%PDF-1.7\n% Company B\n" + (b"2" * 600)

    art_a = store.save_resume(
        tenant_id="tenant-01",
        job_id="job-acme",
        version_id="ver-1",
        official_filename=OFFICIAL_PT,
        configured_official_filename=OFFICIAL_PT,
        pdf_bytes=pdf_a,
        qa_report=_passing_qa(),
    )
    art_b = store.save_resume(
        tenant_id="tenant-01",
        job_id="job-globex",
        version_id="ver-1",
        official_filename=OFFICIAL_PT,
        configured_official_filename=OFFICIAL_PT,
        pdf_bytes=pdf_b,
        qa_report=_passing_qa(),
    )

    assert art_a.official_filename == art_b.official_filename == OFFICIAL_PT
    assert art_a.object_path != art_b.object_path
    assert store.get_bytes(art_a.object_path, tenant_id="tenant-01") == pdf_a
    assert store.get_bytes(art_b.object_path, tenant_id="tenant-01") == pdf_b

    # Atomic open("xb") blocks overwrite
    with pytest.raises(ArtifactAlreadyExistsError):
        store.save_resume(
            tenant_id="tenant-01",
            job_id="job-acme",
            version_id="ver-1",
            official_filename=OFFICIAL_PT,
            configured_official_filename=OFFICIAL_PT,
            pdf_bytes=pdf_b,
            qa_report=_passing_qa(),
        )

    # Cross-tenant read blocked
    with pytest.raises(TenantAccessError):
        store.get_bytes(art_a.object_path, tenant_id="tenant-other")
