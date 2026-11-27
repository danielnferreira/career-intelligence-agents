"""Ground source extraction in immutable PDF text and translate only approved patches."""

import hashlib

from agents_runtime.schemas.cv import CVPatch as AgentPatch
from agents_runtime.schemas.evidence import EvidenceItem, ProfileEvidenceBase
from documents_service import CVBulletPatch, CVDocumentModel, CVPatch, FactQAStatus


def normalized(text: str) -> str:
    return " ".join(text.split())


def validate_extraction(document: CVDocumentModel, pages: list[str]):
    source = normalized(" ".join(pages))
    ignored = {
        "language",
        "version",
        "experience_id",
        "bullet_id",
        "evidence_id",
        "education_id",
        "certification_id",
        "entry_type",
        "separator",
    }

    def walk(value, key=""):
        if key in ignored or value is None:
            return
        if isinstance(value, str):
            if normalized(value) not in source:
                raise ValueError("EXTRACTION_NOT_VERBATIM")
        elif isinstance(value, dict):
            for name, child in value.items():
                walk(child, name)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(document.model_dump(mode="json"))
    # Each company/role/date combination must exist together, in source order.
    offset = 0
    for role in document.experiences:
        start = source.find(normalized(role.company), offset)
        if start < 0:
            raise ValueError("EXTRACTION_CHRONOLOGY_MISMATCH")
        header = source[start : start + 1200]
        if normalized(role.role_title) not in header or normalized(role.date_range) not in header:
            raise ValueError("EXTRACTION_ROLE_MISMATCH")
        offset = start + len(normalized(role.company))


def source_evidence(
    event: dict, template_id: str, pages: list[str], candidate_name: str, language: str
) -> ProfileEvidenceBase:
    items = []
    for page_number, text in enumerate(pages, 1):
        # Bounded contiguous excerpts, anchored and independently checked again by the API.
        for offset in range(0, len(text), 8000):
            excerpt = text[offset : offset + 8000].strip()
            if not excerpt:
                continue
            key = hashlib.sha256(
                f"{template_id}:{page_number}:{offset}:{excerpt}".encode()
            ).hexdigest()
            items.append(
                EvidenceItem(
                    evidence_id=key,
                    category="summary",
                    document_id=template_id,
                    language=language.lower(),
                    page=page_number,
                    section=f"page-{page_number}",
                    excerpt=excerpt,
                    verified=True,
                )
            )
    return ProfileEvidenceBase(
        tenant_id=event["tenant_id"],
        candidate_id=event["user_id"],
        candidate_name=candidate_name,
        items=items,
        base_cv_pt_id=template_id if language == "PT" else None,
        base_cv_en_id=template_id if language == "EN" else None,
    )


def translate_patch(document: CVDocumentModel, patch: AgentPatch) -> CVPatch:
    bullets = [bullet for role in document.experiences for bullet in role.achievements]
    bullets += [
        bullet
        for role in document.experiences
        for client in role.client_engagements
        for bullet in client.achievements
    ]
    translated, summaries = [], list(document.summary_paragraphs)
    used = set()
    for item in patch.items:
        if not item.original_text:
            raise ValueError("PATCH_REQUIRES_SOURCE_TEXT")
        old = normalized(item.original_text)
        if old in map(normalized, document.summary_paragraphs):
            index = next(
                i for i, text in enumerate(document.summary_paragraphs) if normalized(text) == old
            )
            if ("summary", index) in used:
                raise ValueError("DUPLICATE_PATCH_TARGET")
            used.add(("summary", index))
            summaries[index] = item.proposed_text
        else:
            matches = [bullet for bullet in bullets if normalized(bullet.text) == old]
            if len(matches) != 1 or ("bullet", matches[0].bullet_id) in used:
                raise ValueError("UNSUPPORTED_PATCH_TARGET")
            bullet = matches[0]
            used.add(("bullet", bullet.bullet_id))
            translated.append(
                CVBulletPatch(
                    bullet_id=bullet.bullet_id,
                    new_text=item.proposed_text,
                    supporting_evidence_ids=item.evidence_ids,
                )
            )
    if not patch.items:
        raise ValueError("EMPTY_ADAPTATION")
    return CVPatch(
        patch_id=patch.patch_set_id,
        job_id=patch.job_id,
        target_language=document.language,
        fact_qa_status=FactQAStatus.APPROVED,
        new_summary_paragraphs=summaries,
        bullet_patches=translated,
    )
