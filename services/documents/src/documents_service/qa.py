"""Automated Text QA and Visual/Layout QA blocking gates for rendered CV PDFs."""

from __future__ import annotations

import re

import pymupdf

from documents_service.models import (
    DocumentQAReport,
    LayoutSpec,
    TextQAResult,
    VisualQAResult,
)


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _contrast_ratio_against_white(color_int: int) -> float:
    """Compute WCAG 2.x contrast ratio of a 24-bit RGB integer against white (#FFFFFF)."""
    r = ((color_int >> 16) & 0xFF) / 255.0
    g = ((color_int >> 8) & 0xFF) / 255.0
    b = (color_int & 0xFF) / 255.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
    return (1.0 + 0.05) / (lum + 0.05)


def run_text_qa(
    pdf_bytes: bytes,
    *,
    expected_sections: list[str],
    expected_snippets: list[str] | None = None,
) -> TextQAResult:
    """Verify selectable text extraction, section headings, patched snippets, and clean encoding."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = doc.page_count
        page_texts: list[str] = []
        pages_with_text = 0
        encoding_issues: list[str] = []

        for idx, page in enumerate(doc, start=1):
            txt = page.get_text("text")
            if "\ufffd" in txt:
                encoding_issues.append(f"Page {idx}: contains U+FFFD replacement character.")
            # Detect stray C0 control characters (excluding newline, CR, tab)
            if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", txt):
                encoding_issues.append(f"Page {idx}: contains unexpected control characters.")
            cleaned = txt.strip()
            if len(cleaned) >= 15:
                pages_with_text += 1
            page_texts.append(cleaned)
    finally:
        doc.close()

    full_text_norm = _normalize_ws(" ".join(page_texts))
    selectable_chars = len(full_text_norm)

    missing_sections = [
        sec for sec in expected_sections if _normalize_ws(sec).lower() not in full_text_norm.lower()
    ]
    missing_snippets = [
        snip
        for snip in (expected_snippets or [])
        if _normalize_ws(snip).lower() not in full_text_norm.lower()
    ]

    passed = (
        total_pages > 0
        and selectable_chars >= 100
        and pages_with_text == total_pages
        and not missing_sections
        and not missing_snippets
        and not encoding_issues
    )

    return TextQAResult(
        passed=passed,
        selectable_text_chars=selectable_chars,
        pages_with_text=pages_with_text,
        total_pages=total_pages,
        missing_sections=missing_sections,
        missing_snippets=missing_snippets,
        encoding_issues=encoding_issues,
    )


def run_visual_layout_qa(
    pdf_bytes: bytes,
    *,
    expected_page_count: int | None = 4,
    layout: LayoutSpec | None = None,
    margin_tolerance_pt: float = 8.0,
) -> VisualQAResult:
    """Verify page count parity, A4 dimensions, zero blank pages, no margin overflow, and valid fonts."""
    spec = layout or LayoutSpec()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        page_count = doc.page_count
        blank_pages: list[int] = []
        overflow_violations: list[str] = []
        page_size_violations: list[str] = []
        font_issues: list[str] = []

        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            if (
                abs(rect.width - spec.page_width_pt) > 2.0
                or abs(rect.height - spec.page_height_pt) > 2.0
            ):
                page_size_violations.append(
                    f"Page {idx}: dimensions {rect.width:.2f}x{rect.height:.2f}pt "
                    f"deviate from A4 ({spec.page_width_pt}x{spec.page_height_pt}pt)."
                )

            raw_text = page.get_text("text").strip()
            if len(raw_text) < 15:
                blank_pages.append(idx)

            text_dict = page.get_text("dict")
            span_count = 0
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        txt = span.get("text", "").strip()
                        if not txt:
                            continue
                        span_count += 1
                        font_name = span.get("font", "")
                        if not font_name:
                            font_issues.append(f"Page {idx}: text span missing font name.")
                        # Detect hidden micro-text or white-on-white prompt injection in PDF text layer
                        span_size = float(span.get("size", 0.0))
                        span_color = span.get("color")
                        if span_size < 5.0:
                            font_issues.append(
                                f"Page {idx}: hidden micro-text detected (size={span_size:.2f}pt)."
                            )
                        if isinstance(span_color, int):
                            contrast = _contrast_ratio_against_white(span_color)
                            if contrast < 1.5:
                                font_issues.append(
                                    f"Page {idx}: low-contrast/near-white hidden text detected "
                                    f"(color=#{span_color:06X}, contrast={contrast:.2f}:1 < 1.5:1)."
                                )
                        x0, y0, x1, y1 = span["bbox"]
                        if x0 < spec.margin_left_pt - margin_tolerance_pt:
                            overflow_violations.append(
                                f"Page {idx}: left overflow x0={x0:.1f}pt (< {spec.margin_left_pt - margin_tolerance_pt:.1f}pt)"
                            )
                        if x1 > rect.width - spec.margin_right_pt + margin_tolerance_pt:
                            overflow_violations.append(
                                f"Page {idx}: right overflow x1={x1:.1f}pt (> {rect.width - spec.margin_right_pt + margin_tolerance_pt:.1f}pt)"
                            )
                        if y0 < spec.margin_top_pt - margin_tolerance_pt:
                            overflow_violations.append(
                                f"Page {idx}: top overflow y0={y0:.1f}pt (< {spec.margin_top_pt - margin_tolerance_pt:.1f}pt)"
                            )
                        if y1 > rect.height - spec.margin_bottom_pt + margin_tolerance_pt:
                            overflow_violations.append(
                                f"Page {idx}: bottom overflow y1={y1:.1f}pt (> {rect.height - spec.margin_bottom_pt + margin_tolerance_pt:.1f}pt)"
                            )

            if span_count == 0 and idx not in blank_pages:
                blank_pages.append(idx)
    finally:
        doc.close()

    page_count_matches = (
        True if expected_page_count is None else (page_count == expected_page_count)
    )
    passed = (
        page_count > 0
        and page_count_matches
        and not blank_pages
        and not overflow_violations
        and not page_size_violations
        and not font_issues
    )

    return VisualQAResult(
        passed=passed,
        page_count=page_count,
        expected_page_count=expected_page_count,
        page_count_matches=page_count_matches,
        blank_pages=blank_pages,
        overflow_violations=overflow_violations[:20],
        page_size_violations=page_size_violations,
        font_issues=font_issues[:20],
    )


def run_full_document_qa(
    pdf_bytes: bytes,
    *,
    expected_sections: list[str],
    expected_snippets: list[str] | None = None,
    expected_page_count: int | None = 4,
    layout: LayoutSpec | None = None,
) -> DocumentQAReport:
    """Execute both Text QA and Visual/Layout QA gates; both must pass."""
    text_qa = run_text_qa(
        pdf_bytes,
        expected_sections=expected_sections,
        expected_snippets=expected_snippets,
    )
    visual_qa = run_visual_layout_qa(
        pdf_bytes,
        expected_page_count=expected_page_count,
        layout=layout,
    )
    return DocumentQAReport(
        passed=text_qa.passed and visual_qa.passed,
        text_qa=text_qa,
        visual_qa=visual_qa,
    )
