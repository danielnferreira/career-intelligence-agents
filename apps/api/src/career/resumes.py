import hashlib

from career.documents import validate_pdf
from career.domain import ResumePublication, ResumeVersionData
from career.models import Entity, now
from career.repository import Conflict
from career.service import DomainError, Service
from career.storage import ObjectStorage
from career.workflows import WorkflowControl


def filename(service: Service, language: str) -> str:
    from career.domain import TenantData

    tenant = service.get("tenants", "settings")
    if tenant:
        config = TenantData.model_validate(tenant.data)
        return config.download_name_pt if language == "PT" else config.download_name_en
    return f"CV_Candidate_2026_{language}.pdf"


def publish_resume(
    service: Service,
    objects: ObjectStorage,
    run_id: str,
    token: str,
    result: ResumePublication,
    content: bytes,
) -> Entity:
    if service.execution_disabled():
        raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
    if (
        len(content) > service.settings.max_upload_bytes
        or hashlib.sha256(content).hexdigest() != result.sha256
    ):
        raise DomainError("INTEGRITY_ERROR", "Resume size or hash is invalid")
    metadata = validate_pdf(content)
    if metadata["page_count"] != result.expected_page_count or not all(
        page["text"].strip() for page in metadata["pages"]
    ):
        raise DomainError("DOCUMENT_QA_REQUIRED", "Page count and selectable text checks failed")
    run = service.get("workflow_runs", run_id)
    if not run:
        raise DomainError("NOT_FOUND", "Run not found")
    WorkflowControl.verify_lease(run.data, token)
    event = run.data["event"]
    pinned = event["payload"]
    if (
        event["operation"] != "resume"
        or result.job_id != event["job_id"]
        or result.profile_version != event["profile_version"]
        or any(
            pinned.get(field) != getattr(result, field)
            for field in ("template_id", "language", "job_snapshot_id")
        )
    ):
        raise DomainError("INVALID_RESULT", "Result does not match the pinned generation request")
    template = service.get("resume_templates", result.template_id)
    if not template or template.data["language"] != result.language:
        raise DomainError("INVALID_TEMPLATE", "Base resume language mismatch")
    for evidence_id in result.evidence_ids:
        evidence = service.get("evidence", evidence_id)
        if (
            not evidence
            or not evidence.data.get("verified")
            or evidence.data.get("document_id") != result.template_id
        ):
            raise DomainError(
                "EVIDENCE_REQUIRED", "Every claim must reference verified source evidence"
            )
    name = filename(service, result.language)
    key = f"{service.settings.namespace}/tenants/{service.p.tenant_id}/jobs/{result.job_id}/resumes/{result.version_id}/{name}"
    data = ResumeVersionData(
        **result.model_dump(),
        object_key=key,
        filename=name,
        size=len(content),
        page_count=metadata["page_count"],
    ).model_dump(mode="json")
    lease = service.begin_upload()
    try:
        objects.put_original(key, content)
        run_key, version_key = f"workflow_runs/{run_id}", f"resume_versions/{result.version_id}"
        audit = Entity(data=service.audit("publish_resume", "resume_versions", result.version_id))
        audit_key = f"audit_events/{audit.id}"

        def apply(rows):
            runtime = rows["control/runtime"]
            global_control = rows["@config/ai_control"]
            if (
                service.kill
                or not global_control
                or global_control.data.get("paused") is not False
                or bool(runtime and runtime.data.get("kill_switch"))
            ):
                raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
            current = rows[run_key]
            if not current:
                raise DomainError("NOT_FOUND", "Run not found")
            WorkflowControl.verify_lease(current.data, token)
            existing = rows[version_key]
            if existing:
                if existing.data["sha256"] != result.sha256 or any(
                    existing.data.get(k) != v
                    for k, v in data.items()
                    if k not in ("approval", "approved_by", "approved_at")
                ):
                    raise Conflict("Resume versions cannot be overwritten")
                return {version_key: existing}
            versions = list(current.data.get("result_version_ids", []))
            if result.version_id not in versions:
                versions.append(result.version_id)
            return {
                version_key: Entity(id=result.version_id, data=data),
                audit_key: audit,
                run_key: current.model_copy(
                    update={
                        "data": {**current.data, "result_version_ids": versions},
                        "version": current.version + 1,
                        "updated_at": now(),
                    }
                ),
            }

        return service.repo.transact(
            service.p, [run_key, version_key, audit_key, "@config/ai_control"], apply
        )[version_key]
    finally:
        service.end_upload(lease)


def approve_resume(service: Service, version_id: str, expected: int) -> Entity:
    row = service.get("resume_versions", version_id)
    if not row:
        raise DomainError("NOT_FOUND", "Resume not found")
    if any(row.data.get(key) != "passed" for key in ("factual_qa", "text_qa", "visual_qa")):
        raise DomainError("QA_REQUIRED", "Factual, text and visual QA must pass")
    data = ResumeVersionData.model_validate(row.data)
    approved = data.model_copy(
        update={"approval": "approved", "approved_by": service.p.user_id, "approved_at": now()}
    )
    return service.save("resume_versions", version_id, approved.model_dump(mode="json"), expected)
