from datetime import datetime, timedelta
from urllib.parse import urlsplit

from career.models import ApplicationStatus, Entity, now
from career.service import DomainError, Service

STAGES = {
    "DISCOVERED": ApplicationStatus.FOUND,
    "SHORTLISTED": ApplicationStatus.SELECTED,
    "CV_DRAFTING": ApplicationStatus.PREPARING,
    "CV_APPROVED": ApplicationStatus.READY,
    "READY_TO_APPLY": ApplicationStatus.READY,
    "APPLIED_MANUALLY": ApplicationStatus.SENT,
    "INTERVIEWING": ApplicationStatus.INTERVIEW,
    "OFFER": ApplicationStatus.OFFER,
    "REJECTED": ApplicationStatus.REJECTED,
    "ARCHIVED": ApplicationStatus.ARCHIVED,
}


def stage_of(data: dict) -> str:
    if data.get("stage") in STAGES:
        return data["stage"]
    return next((key for key, value in STAGES.items() if value == data.get("status")), "DISCOVERED")


def change_stage(service: Service, job_id: str, stage: str) -> Entity:
    if stage == "APPLIED_MANUALLY":
        raise DomainError(
            "MANUAL_CONFIRMATION_REQUIRED", "Use explicit manual submission confirmation"
        )
    if stage not in STAGES or not service.get("jobs", job_id):
        raise DomainError("NOT_FOUND", "Job or application stage not found")
    old = service.get("applications", job_id)
    data = {
        **(old.data if old else {}),
        "job_id": job_id,
        "stage": stage,
        "status": STAGES[stage].value,
        "manually_confirmed": old.data.get("manually_confirmed", False) if old else False,
    }
    return service.save("applications", job_id, data, old.version if old else 0)


def confirm_manual(
    service: Service,
    job_id: str,
    url: str,
    submitted_at: datetime,
    confirmed: bool,
    resume_id: str | None,
    notes: str,
) -> Entity:
    if not confirmed:
        raise DomainError("MANUAL_CONFIRMATION_REQUIRED", "Explicit confirmation is required")
    if not service.get("jobs", job_id):
        raise DomainError("NOT_FOUND", "Job not found")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or len(url) > 2048
    ):
        raise DomainError("INVALID_URL", "A valid HTTPS submission URL is required")
    if submitted_at.tzinfo is None or submitted_at > now() + timedelta(minutes=5):
        raise DomainError(
            "INVALID_TIMESTAMP", "Provide an actual timezone-aware manual submission time"
        )
    if len(notes) > 5000:
        raise DomainError("INVALID_INPUT", "Notes exceed the size limit")
    if resume_id:
        resume = service.get("resume_versions", resume_id)
        if (
            not resume
            or resume.data.get("job_id") != job_id
            or resume.data.get("approval") != "approved"
        ):
            raise DomainError("APPROVAL_REQUIRED", "Attached resume must be approved for this job")
    key = f"applications/{job_id}"
    audit = Entity(data=service.audit("confirm_manual_application", "applications", job_id))
    audit_key = f"audit_events/{audit.id}"

    def apply(rows):
        old = rows[key]
        if (
            old
            and old.data.get("manually_confirmed")
            and old.data.get("submitted_at") == submitted_at.isoformat()
        ):
            return {key: old}
        return {
            key: Entity(
                id=job_id,
                version=old.version + 1 if old else 1,
                created_at=old.created_at if old else now(),
                data={
                    **(old.data if old else {}),
                    "job_id": job_id,
                    "stage": "APPLIED_MANUALLY",
                    "status": ApplicationStatus.SENT.value,
                    "manually_confirmed": True,
                    "external_submission_url": url,
                    "submitted_at": submitted_at.isoformat(),
                    "resume_version_id": resume_id,
                    "notes": notes,
                },
            ),
            audit_key: audit,
        }

    return service.repo.transact(service.p, [key, audit_key], apply)[key]
