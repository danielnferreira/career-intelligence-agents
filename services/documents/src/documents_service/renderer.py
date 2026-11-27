"""Faithful A4 executive PDF renderer reproducing the 2026 visual template specification."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from documents_service.models import (
    CVDocumentModel,
    CVPatch,
    FactQAStatus,
    LayoutSpec,
)


class RenderBlockedError(RuntimeError):
    """Raised when rendering is attempted with an unapproved or Fact-QA-rejected patch."""


@dataclass(frozen=True)
class FontBundle:
    family_name: str
    regular: str
    bold: str
    italic: str
    bold_italic: str


_REGISTERED_BUNDLE: FontBundle | None = None


def _resolve_font_bundle() -> FontBundle:
    """Register Calibri (Windows) or metric-compatible Carlito (Linux), falling back to Helvetica."""
    global _REGISTERED_BUNDLE
    if _REGISTERED_BUNDLE is not None:
        return _REGISTERED_BUNDLE

    candidates = [
        # Windows native Calibri
        (
            "Calibri",
            Path(r"C:\Windows\Fonts\calibri.ttf"),
            Path(r"C:\Windows\Fonts\calibrib.ttf"),
            Path(r"C:\Windows\Fonts\calibrii.ttf"),
            Path(r"C:\Windows\Fonts\calibriz.ttf"),
        ),
        # Linux metric-compatible Carlito (Debian/Ubuntu fonts-crosextra-carlito)
        (
            "Carlito",
            Path("/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf"),
            Path("/usr/share/fonts/truetype/crosextra/Carlito-Bold.ttf"),
            Path("/usr/share/fonts/truetype/crosextra/Carlito-Italic.ttf"),
            Path("/usr/share/fonts/truetype/crosextra/Carlito-BoldItalic.ttf"),
        ),
        # Linux fallback DejaVuSans
        (
            "DejaVuSans",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
        ),
    ]

    for fam, reg_p, bold_p, ital_p, bi_p in candidates:
        if reg_p.exists() and bold_p.exists() and ital_p.exists():
            reg_name = f"{fam}-Regular"
            bold_name = f"{fam}-Bold"
            ital_name = f"{fam}-Italic"
            bi_name = f"{fam}-BoldItalic"
            pdfmetrics.registerFont(TTFont(reg_name, str(reg_p)))
            pdfmetrics.registerFont(TTFont(bold_name, str(bold_p)))
            pdfmetrics.registerFont(TTFont(ital_name, str(ital_p)))
            if bi_p.exists():
                pdfmetrics.registerFont(TTFont(bi_name, str(bi_p)))
            else:
                bi_name = bold_name
            pdfmetrics.registerFontFamily(
                fam,
                normal=reg_name,
                bold=bold_name,
                italic=ital_name,
                boldItalic=bi_name,
            )
            _REGISTERED_BUNDLE = FontBundle(
                family_name=fam,
                regular=reg_name,
                bold=bold_name,
                italic=ital_name,
                bold_italic=bi_name,
            )
            return _REGISTERED_BUNDLE

    _REGISTERED_BUNDLE = FontBundle(
        family_name="Helvetica",
        regular="Helvetica",
        bold="Helvetica-Bold",
        italic="Helvetica-Oblique",
        bold_italic="Helvetica-BoldOblique",
    )
    return _REGISTERED_BUNDLE


class _SectionRuleFlowable(Flowable):
    """Draws the exact 1.44pt full-width #156082 rule below each section heading."""

    def __init__(
        self, width_pt: float, height_pt: float, color_hex: str, x_offset_pt: float = -1.44
    ):
        super().__init__()
        self.width = width_pt
        self.height = height_pt
        self._color = colors.HexColor(color_hex)
        self._x_offset = x_offset_pt

    def draw(self) -> None:
        self.canv.saveState()
        self.canv.setFillColor(self._color)
        self.canv.rect(self._x_offset, 0, self.width, self.height, stroke=0, fill=1)
        self.canv.restoreState()


def apply_approved_patch(doc: CVDocumentModel, patch: CVPatch) -> CVDocumentModel:
    """Return a new CVDocumentModel with an APPROVED patch applied (blocking unapproved patches)."""
    if patch.fact_qa_status != FactQAStatus.APPROVED:
        raise RenderBlockedError(
            f"Rendering blocked: patch {patch.patch_id!r} has fact_qa_status="
            f"{patch.fact_qa_status.value!r} (must be 'approved')."
        )
    if patch.target_language != doc.language:
        raise RenderBlockedError(
            f"Patch target language {patch.target_language.value!r} does not match "
            f"document language {doc.language.value!r}."
        )

    patched = doc.model_copy(deep=True)
    if patch.new_headline:
        patched.headline = patch.new_headline
    if patch.new_summary_paragraphs:
        patched.summary_paragraphs = list(patch.new_summary_paragraphs)

    if patch.bullet_patches:
        patch_map = {bp.bullet_id: bp for bp in patch.bullet_patches}
        matched_ids: set[str] = set()

        for exp in patched.experiences:
            for ach in exp.achievements:
                if ach.bullet_id in patch_map:
                    bp = patch_map[ach.bullet_id]
                    ach.text = bp.new_text
                    if bp.new_lead_label is not None:
                        ach.lead_label = bp.new_lead_label
                    matched_ids.add(ach.bullet_id)
            for eng in exp.client_engagements:
                for ach in eng.achievements:
                    if ach.bullet_id in patch_map:
                        bp = patch_map[ach.bullet_id]
                        ach.text = bp.new_text
                        if bp.new_lead_label is not None:
                            ach.lead_label = bp.new_lead_label
                        matched_ids.add(ach.bullet_id)

        missing = set(patch_map) - matched_ids
        if missing:
            raise RenderBlockedError(f"Patch references unknown bullet_id(s): {sorted(missing)}")

    return patched


def _draw_page_photo_overlay(
    canvas,
    doc_template,
    *,
    photo_bytes: bytes | None,
    layout: LayoutSpec,
) -> None:
    """Optionally draw circular top-right headshot on Page 1 matching exact base CV bbox."""
    if not photo_bytes:
        return
    x0, y0_top, x1, y1_top = layout.photo_bbox_pt
    w = x1 - x0
    h = y1_top - y0_top
    # Convert top-down PDF coordinates to ReportLab bottom-up coordinates
    y_bottom = layout.page_height_pt - y1_top
    cx = x0 + w / 2.0
    cy = y_bottom + h / 2.0
    r = min(w, h) / 2.0

    canvas.saveState()
    clip_path = canvas.beginPath()
    clip_path.circle(cx, cy, r)
    canvas.clipPath(clip_path, stroke=0, fill=0)
    img = ImageReader(io.BytesIO(photo_bytes))
    canvas.drawImage(img, x0, y_bottom, width=w, height=h, mask="auto")
    canvas.restoreState()


def render_cv_pdf(
    doc: CVDocumentModel,
    *,
    patch: CVPatch | None = None,
    require_approved_patch: bool = True,
    allow_unpatched_base_preview: bool = False,
    layout: LayoutSpec | None = None,
    photo_bytes: bytes | None = None,
) -> bytes:
    """Render a CVDocumentModel into a deterministic A4 executive PDF with selectable text.

    By default (`require_approved_patch=True`), rendering is blocked unless a Fact-QA-approved
    CVPatch is supplied. Base-CV preview callers must explicitly set
    `allow_unpatched_base_preview=True` (with `patch=None`).
    """
    if patch is not None:
        active_doc = apply_approved_patch(doc, patch)
    elif require_approved_patch and not allow_unpatched_base_preview:
        raise RenderBlockedError(
            "Rendering blocked: an approved CVPatch is required (or explicit allow_unpatched_base_preview=True)."
        )
    else:
        active_doc = doc

    spec = layout or LayoutSpec()
    fonts = _resolve_font_bundle()

    buffer = io.BytesIO()
    pdf_doc = SimpleDocTemplate(
        buffer,
        pagesize=(spec.page_width_pt, spec.page_height_pt),
        leftMargin=spec.margin_left_pt,
        rightMargin=spec.margin_right_pt,
        topMargin=spec.margin_top_pt,
        bottomMargin=spec.margin_bottom_pt,
        title=f"{active_doc.full_name} - CV ({active_doc.language.value})",
        author=active_doc.full_name,
    )

    header_indent = max(0.0, spec.header_left_pt - spec.margin_left_pt)
    header_right_reserve = 78.0 if photo_bytes else 0.0

    style_name = ParagraphStyle(
        "CVName",
        fontName=fonts.bold,
        fontSize=spec.font_size_name_pt,
        leading=spec.font_size_name_pt * 1.18,
        textColor=colors.HexColor(spec.color_primary_accent),
        leftIndent=header_indent,
        rightIndent=header_right_reserve,
        spaceAfter=4.5,
    )
    style_headline = ParagraphStyle(
        "CVHeadline",
        fontName=fonts.bold,
        fontSize=spec.font_size_headline_pt,
        leading=spec.line_height_headline_pt,
        textColor=colors.HexColor(spec.color_heading_dark),
        leftIndent=header_indent,
        rightIndent=header_right_reserve,
        spaceAfter=5.0,
    )
    style_contact = ParagraphStyle(
        "CVContact",
        fontName=fonts.regular,
        fontSize=spec.font_size_contact_pt,
        leading=spec.line_height_contact_pt,
        textColor=colors.HexColor(spec.color_muted_meta),
        leftIndent=header_indent,
        spaceAfter=2.0,
    )
    style_section = ParagraphStyle(
        "CVSection",
        fontName=fonts.bold,
        fontSize=spec.font_size_section_pt,
        leading=spec.font_size_section_pt * 1.2,
        textColor=colors.HexColor(spec.color_primary_accent),
        spaceBefore=12.0,
        spaceAfter=3.5,
        keepWithNext=True,
    )
    style_body = ParagraphStyle(
        "CVBody",
        fontName=fonts.regular,
        fontSize=spec.font_size_body_pt,
        leading=spec.line_height_body_pt,
        textColor=colors.HexColor(spec.color_body_text),
        spaceAfter=spec.paragraph_gap_pt,
    )
    style_company = ParagraphStyle(
        "CVCompany",
        fontName=fonts.bold,
        fontSize=spec.font_size_company_pt,
        leading=spec.font_size_company_pt * 1.22,
        textColor=colors.HexColor(spec.color_heading_dark),
        spaceBefore=8.0,
        spaceAfter=1.8,
        keepWithNext=True,
    )
    style_meta = ParagraphStyle(
        "CVMeta",
        fontName=fonts.regular,
        fontSize=spec.font_size_meta_pt,
        leading=spec.font_size_meta_pt * 1.22,
        textColor=colors.HexColor(spec.color_muted_meta),
        spaceAfter=4.0,
        keepWithNext=True,
    )
    style_subclient = ParagraphStyle(
        "CVSubclient",
        fontName=fonts.bold,
        fontSize=spec.font_size_subclient_pt,
        leading=spec.font_size_subclient_pt * 1.25,
        textColor=colors.HexColor(spec.color_primary_accent),
        spaceBefore=5.5,
        spaceAfter=3.0,
        keepWithNext=True,
    )
    bullet_left = max(0.0, spec.bullet_x_pt - spec.margin_left_pt)
    style_bullet = ParagraphStyle(
        "CVBullet",
        fontName=fonts.regular,
        fontSize=spec.font_size_body_pt,
        leading=spec.line_height_body_pt,
        textColor=colors.HexColor(spec.color_body_text),
        leftIndent=bullet_left,
        bulletIndent=bullet_left,
        firstLineIndent=0.0,
        spaceAfter=spec.bullet_gap_pt,
    )
    style_edu_sub = ParagraphStyle(
        "CVEduSub",
        fontName=fonts.bold,
        fontSize=spec.font_size_body_pt,
        leading=spec.line_height_body_pt,
        textColor=colors.HexColor(spec.color_heading_dark),
        spaceBefore=6.0,
        spaceAfter=3.5,
        keepWithNext=True,
    )

    story: list[Flowable] = []
    titles = active_doc.section_titles
    rule_width = spec.rule_x_end_pt - spec.rule_x_start_pt
    rule_offset = spec.rule_x_start_pt - spec.margin_left_pt

    def add_section_heading(title: str) -> None:
        story.append(
            KeepTogether(
                [
                    Paragraph(escape(title), style_section),
                    _SectionRuleFlowable(
                        width_pt=rule_width,
                        height_pt=spec.rule_height_pt,
                        color_hex=spec.color_primary_accent,
                        x_offset_pt=rule_offset,
                    ),
                    Spacer(1, 5.5),
                ]
            )
        )

    def make_bullet(text_markup: str) -> Paragraph:
        glyph = (
            f'<font name="{fonts.regular}" size="{spec.font_size_bullet_glyph_pt}" '
            f'color="{spec.color_primary_accent}">•</font>&nbsp;&nbsp;'
        )
        return Paragraph(f"{glyph}{text_markup}", style_bullet)

    # 1. Header
    story.append(Paragraph(escape(active_doc.full_name.upper()), style_name))
    story.append(Paragraph(escape(active_doc.headline), style_headline))

    email_esc = escape(active_doc.email)
    contact_line_1 = (
        f"{escape(active_doc.location)}  •  "
        f'<a href="mailto:{email_esc}" color="{spec.color_muted_meta}">{email_esc}</a>  •  '
        f"{escape(active_doc.phone)}"
    )
    story.append(Paragraph(contact_line_1, style_contact))

    linkedin_clean = active_doc.linkedin_url.strip()
    linkedin_href = (
        linkedin_clean
        if linkedin_clean.startswith(("http://", "https://"))
        else f"https://{linkedin_clean}"
    )
    linkedin_part = (
        f'LinkedIn: <a href="{escape(linkedin_href)}" color="{spec.color_primary_accent}">'
        f"<u>{escape(linkedin_clean)}</u></a>"
    )
    if active_doc.citizenship:
        contact_line_2 = f"{linkedin_part}  •  Citizenship: {escape(active_doc.citizenship)}"
    else:
        contact_line_2 = linkedin_part
    story.append(Paragraph(contact_line_2, style_contact))

    # 2. Summary
    add_section_heading(titles["summary"])
    for para in active_doc.summary_paragraphs:
        story.append(Paragraph(escape(para), style_body))

    # 3. Professional Experience
    add_section_heading(titles["experience"])
    for exp in active_doc.experiences:
        company_markup = (
            f'<font name="{fonts.bold}" size="{spec.font_size_company_pt}" color="{spec.color_heading_dark}">'
            f"{escape(exp.company)}</font>"
            f'<font name="{fonts.regular}" size="{spec.font_size_company_pt}" color="{spec.color_muted_meta}">'
            f" — </font>"
            f'<font name="{fonts.italic}" size="{spec.font_size_role_pt}" color="{spec.color_heading_dark}">'
            f"{escape(exp.role_title)}</font>"
        )
        header_block: list[Flowable] = [
            Paragraph(company_markup, style_company),
            Paragraph(
                f"{escape(exp.location)}  |  {escape(exp.date_range)}",
                style_meta,
            ),
        ]
        if exp.overview:
            header_block.append(Paragraph(escape(exp.overview), style_body))

        story.append(KeepTogether(header_block))

        for ach in exp.achievements:
            if ach.lead_label:
                markup = (
                    f'<font name="{fonts.bold}" color="{spec.color_heading_dark}">'
                    f"{escape(ach.lead_label)}:</font> {escape(ach.text)}"
                )
            else:
                markup = escape(ach.text)
            story.append(make_bullet(markup))

        for eng in exp.client_engagements:
            eng_head = Paragraph(escape(eng.client_heading), style_subclient)
            if eng.achievements:
                first_ach = eng.achievements[0]
                first_markup = (
                    f'<font name="{fonts.bold}" color="{spec.color_heading_dark}">'
                    f"{escape(first_ach.lead_label)}:</font> {escape(first_ach.text)}"
                    if first_ach.lead_label
                    else escape(first_ach.text)
                )
                story.append(KeepTogether([eng_head, make_bullet(first_markup)]))
                for ach in eng.achievements[1:]:
                    markup = (
                        f'<font name="{fonts.bold}" color="{spec.color_heading_dark}">'
                        f"{escape(ach.lead_label)}:</font> {escape(ach.text)}"
                        if ach.lead_label
                        else escape(ach.text)
                    )
                    story.append(make_bullet(markup))
            else:
                story.append(eng_head)

    # 4. Education
    if active_doc.education:
        add_section_heading(titles["education"])
        degrees = [e for e in active_doc.education if e.entry_type != "executive_extension"]
        extensions = [e for e in active_doc.education if e.entry_type == "executive_extension"]

        for edu in degrees:
            markup = (
                f'<font name="{fonts.bold}" color="{spec.color_heading_dark}">'
                f"{escape(edu.bold_prefix)}{escape(edu.separator)}</font>"
                f"{escape(edu.regular_detail)}"
            )
            story.append(make_bullet(markup))

        if extensions:
            story.append(Paragraph(escape(titles["extensions"]), style_edu_sub))
            for ext in extensions:
                markup = (
                    f'<font name="{fonts.bold}" color="{spec.color_heading_dark}">'
                    f"{escape(ext.bold_prefix)}{escape(ext.separator)}</font>"
                    f"{escape(ext.regular_detail)}"
                )
                story.append(make_bullet(markup))

    # 5. Certifications
    if active_doc.certifications:
        add_section_heading(titles["certifications"])
        for cert in active_doc.certifications:
            story.append(make_bullet(escape(cert.name)))

    def on_first_page(canv, doc_tpl) -> None:
        _draw_page_photo_overlay(canv, doc_tpl, photo_bytes=photo_bytes, layout=spec)

    pdf_doc.build(story, onFirstPage=on_first_page)
    return buffer.getvalue()
