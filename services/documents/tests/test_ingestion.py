"""Tests for immutable base CV ingestion and safe local bootstrap controls."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from documents_service.ingestion import (
    BootstrapDisabledError,
    IngestionError,
    load_local_bootstrap_cv,
    validate_base_cv_bytes,
)
from documents_service.models import CVDocumentModel, CVLanguage
from documents_service.renderer import render_cv_pdf


def test_validate_synthetic_pt_and_en_base_cvs(
    synthetic_cv_pt: CVDocumentModel,
    synthetic_cv_en: CVDocumentModel,
) -> None:
    pt_bytes = render_cv_pdf(synthetic_cv_pt, allow_unpatched_base_preview=True)
    en_bytes = render_cv_pdf(synthetic_cv_en, allow_unpatched_base_preview=True)

    pt_res = validate_base_cv_bytes(
        pt_bytes, "CV_Alex_Rivera_2026_PT.pdf", CVLanguage.PT, expected_pages=None
    )
    en_res = validate_base_cv_bytes(
        en_bytes, "CV_Alex_Rivera_2026_EN.pdf", CVLanguage.EN, expected_pages=None
    )

    assert pt_res.selectable_text_verified is True
    assert en_res.selectable_text_verified is True
    assert len(pt_res.sha256) == 64
    assert pt_res.sha256 != en_res.sha256
    assert len(pt_res.extracted_evidence) > 10
    assert all(ev.validation_status == "verified_from_base_cv" for ev in pt_res.extracted_evidence)


def test_ingestion_rejects_invalid_and_blank_pdfs() -> None:
    with pytest.raises(IngestionError, match="too small"):
        validate_base_cv_bytes(b"tiny", "bad.pdf", CVLanguage.EN)

    with pytest.raises(IngestionError, match="missing %PDF-"):
        validate_base_cv_bytes(b"X" * 1024, "not_a_pdf.pdf", CVLanguage.EN)

    # Create a valid PDF with a blank page (no selectable text)
    blank_doc = pymupdf.open()
    blank_doc.new_page(width=595.32, height=841.92)
    blank_bytes = blank_doc.tobytes()
    blank_doc.close()

    with pytest.raises(IngestionError, match="Selectable text check failed"):
        validate_base_cv_bytes(blank_bytes, "blank.pdf", CVLanguage.EN, expected_pages=1)


def test_local_bootstrap_requires_opt_in_and_blocks_cloud_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    synthetic_cv_en: CVDocumentModel,
) -> None:
    pdf_path = tmp_path / "CV_Alex_Rivera_2026_EN.pdf"
    pdf_path.write_bytes(render_cv_pdf(synthetic_cv_en, allow_unpatched_base_preview=True))

    # Refused without explicit opt-in
    with pytest.raises(BootstrapDisabledError, match="allow_local_bootstrap=True"):
        load_local_bootstrap_cv(pdf_path, CVLanguage.EN)

    # Refused inside Cloud Run runtime even with opt-in
    monkeypatch.setenv("K_SERVICE", "agentes-documents-service")
    with pytest.raises(BootstrapDisabledError, match="Cloud Run"):
        load_local_bootstrap_cv(pdf_path, CVLanguage.EN, allow_local_bootstrap=True)

    # Allowed explicitly in local dev mode
    monkeypatch.delenv("K_SERVICE", raising=False)
    res = load_local_bootstrap_cv(
        pdf_path,
        CVLanguage.EN,
        allow_local_bootstrap=True,
        expected_pages=None,
    )
    assert res.filename == "CV_Alex_Rivera_2026_EN.pdf"
    assert res.selectable_text_verified is True
