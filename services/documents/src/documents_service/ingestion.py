"""Immutable base CV ingestion, integrity verification, and safe local bootstrap loader."""

from __future__ import annotations

import hashlib
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path

import pymupdf

from documents_service.models import CVLanguage, EvidenceAnchor, IngestionResult

MIN_PDF_BYTES = 512
MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB
PDF_MAGIC_HEADER = b"%PDF-"


class IngestionError(ValueError):
    """Raised when a base CV fails format, integrity, or selectable-text validation."""


class BootstrapDisabledError(RuntimeError):
    """Raised when local filesystem bootstrap is attempted without explicit opt-in or in Cloud Run."""


class BaseCVEvidenceExtractor(ABC):
    """Interface for extracting verified, page-anchored evidence records from an immutable base CV."""

    @abstractmethod
    def extract(
        self,
        page_texts: list[str],
        language: CVLanguage,
        version: str = "2026-base",
    ) -> list[EvidenceAnchor]:
        """Extract verifiable evidence anchors from per-page CV text."""


class HeuristicSectionExtractor(BaseCVEvidenceExtractor):
    """Deterministic bullet/line evidence extractor for base CVs (zero LLM inference/hallucination)."""

    def extract(
        self,
        page_texts: list[str],
        language: CVLanguage,
        version: str = "2026-base",
    ) -> list[EvidenceAnchor]:
        anchors: list[EvidenceAnchor] = []
        counter = 1
        source_doc = "PT" if language == CVLanguage.PT else "EN"

        for page_idx, raw_text in enumerate(page_texts, start=1):
            for raw_line in raw_text.splitlines():
                line = re.sub(r"\s+", " ", raw_line).strip()
                if not line:
                    continue
                if line.startswith(("•", "-", "▪")) and len(line) >= 12:
                    cleaned = line.lstrip("•-▪ ").strip()
                    anchors.append(
                        EvidenceAnchor(
                            evidence_id=f"EV-{source_doc}-{page_idx:02d}-{counter:03d}",
                            source_doc=source_doc,
                            page=page_idx,
                            excerpt=cleaned,
                            version=version,
                            validation_status="verified_from_base_cv",
                        )
                    )
                    counter += 1
        return anchors


def compute_sha256(data: bytes) -> str:
    """Compute uppercase SHA-256 hex digest."""
    return hashlib.sha256(data).hexdigest().upper()


def validate_base_cv_bytes(
    pdf_bytes: bytes,
    filename: str,
    language: CVLanguage,
    *,
    expected_pages: int | None = 4,
    extractor: BaseCVEvidenceExtractor | None = None,
    version: str = "2026-base",
) -> IngestionResult:
    """Validate an immutable base CV PDF in memory without mutating or persisting raw PII."""
    size_bytes = len(pdf_bytes)
    if size_bytes < MIN_PDF_BYTES:
        raise IngestionError(
            f"PDF too small ({size_bytes} bytes); minimum is {MIN_PDF_BYTES} bytes."
        )
    if size_bytes > MAX_PDF_BYTES:
        raise IngestionError(f"PDF exceeds maximum allowed size ({MAX_PDF_BYTES} bytes).")
    if not pdf_bytes.startswith(PDF_MAGIC_HEADER):
        raise IngestionError("Invalid file format: missing %PDF- header.")

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise IngestionError(f"Unable to parse PDF document: {exc}") from exc

    try:
        if doc.is_encrypted:
            raise IngestionError("Encrypted PDFs are not supported for base CV ingestion.")

        page_count = doc.page_count
        if page_count <= 0:
            raise IngestionError("PDF contains zero pages.")
        if expected_pages is not None and page_count != expected_pages:
            raise IngestionError(
                f"Expected {expected_pages} pages for base CV, but found {page_count}."
            )

        page_texts: list[str] = []
        page_dimensions: list[tuple[float, float]] = []
        non_empty_pages = 0

        for page in doc:
            rect = page.rect
            page_dimensions.append((round(rect.width, 2), round(rect.height, 2)))
            text = page.get_text("text").strip()
            if "\ufffd" in text:
                raise IngestionError(
                    f"Encoding garble (U+FFFD replacement char) detected on page {page.number + 1}."
                )
            if len(text) >= 20:
                non_empty_pages += 1
            page_texts.append(text)

        selectable_ok = non_empty_pages == page_count
        if not selectable_ok:
            raise IngestionError(
                f"Selectable text check failed: only {non_empty_pages}/{page_count} pages have extractable text."
            )

        pdf_format = str(doc.metadata.get("format") or "PDF")
    finally:
        doc.close()

    active_extractor = extractor or HeuristicSectionExtractor()
    extracted = active_extractor.extract(page_texts, language=language, version=version)

    return IngestionResult(
        filename=filename,
        language=language,
        size_bytes=size_bytes,
        page_count=page_count,
        sha256=compute_sha256(pdf_bytes),
        pdf_format=pdf_format,
        selectable_text_verified=selectable_ok,
        page_texts=page_texts,
        page_dimensions_pt=page_dimensions,
        extracted_evidence=extracted,
    )


def load_local_bootstrap_cv(
    local_path: Path,
    language: CVLanguage,
    *,
    allow_local_bootstrap: bool = False,
    expected_pages: int | None = 4,
    extractor: BaseCVEvidenceExtractor | None = None,
) -> IngestionResult:
    """Safely load a local base CV ONLY during explicit local bootstrap (never on Cloud Run)."""
    if os.environ.get("K_SERVICE") or os.environ.get("CLOUD_RUN_JOB"):
        raise BootstrapDisabledError(
            "Local filesystem CV bootstrap is strictly forbidden inside Cloud Run runtime."
        )
    if not allow_local_bootstrap:
        raise BootstrapDisabledError(
            "Local bootstrap requires explicit allow_local_bootstrap=True opt-in."
        )

    resolved = Path(local_path)
    if not resolved.exists() or not resolved.is_file():
        raise IngestionError(f"Local bootstrap CV file not found: {resolved.name}")

    pdf_bytes = resolved.read_bytes()
    return validate_base_cv_bytes(
        pdf_bytes=pdf_bytes,
        filename=resolved.name,
        language=language,
        expected_pages=expected_pages,
        extractor=extractor,
    )
