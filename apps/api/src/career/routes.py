import hashlib

from fastapi import Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import Field

from career.domain import (
    AgentRunData,
    EvidenceData,
    JobData,
    MarketInsightData,
    MatchAssessmentData,
    RequirementData,
    ResumePublication,
    ResumeVersionData,
    TenantData,
    UsageEventData,
)
from career.models import Preferences, Principal, StrictModel, new_id
from career.privacy import Privacy
from career.resumes import publish_resume
from career.service import DomainError, search_tokens, validate_url
from career.worker_auth import authenticate_worker, scoped_service
from career.workflows import WorkflowControl


class PrivacyRequest(StrictModel):
    idempotency_key: str
    confirmed: bool = False


class Completion(StrictModel):
    success: bool
    error_code: str | None = Field(default=None, pattern=r"^[A-Z0-9_]{1,80}$")


def install_routes(app, get_service, objects, repo, settings, authenticate):
    def worker(request: Request, identity=Depends(authenticate_worker)):
        return scoped_service(request, repo(), settings)

    def workflow(request: Request, scoped=Depends(worker)):
        service, scope = scoped
        if scope.purpose != "workflow":
            raise HTTPException(403, "Workflow capability required")
        return service, scope.resource_id, request.headers.get("x-lease-token", "")

    @app.post("/internal/work/claim")
    def claim(scoped=Depends(workflow)):
        service, run_id, _ = scoped
        run = WorkflowControl(service).claim(run_id)
        event = run.data["event"]
        result: dict = {"run": run.model_dump(mode="json")}
        if event.get("profile_version"):
            profile = service.get("profile_versions", str(event["profile_version"]))
            result["profile"] = profile.model_dump(mode="json") if profile else None
        if event.get("payload", {}).get("job_snapshot_id"):
            snapshot = service.get("job_snapshots", event["payload"]["job_snapshot_id"])
            result["job_snapshot"] = snapshot.model_dump(mode="json") if snapshot else None
        prefs = service.get("search_preferences", "current")
        result["preferences"] = (
            prefs.model_dump(mode="json")
            if prefs
            else {"id": "current", "data": Preferences().model_dump(mode="json")}
        )
        return result

    @app.post("/internal/work/heartbeat")
    def heartbeat(scoped=Depends(workflow)):
        service, run_id, token = scoped
        return WorkflowControl(service).heartbeat(run_id, token).model_dump(mode="json")

    from career.ai_quota import CallReservation, reserve_call
    from career.checkpoints import CheckpointInput, load_checkpoint, save_checkpoint

    @app.post("/internal/work/checkpoint")
    def checkpoint(input: CheckpointInput, scoped=Depends(workflow)):
        service, run_id, token = scoped
        return save_checkpoint(service, objects(), run_id, token, input)

    @app.get("/internal/work/checkpoint")
    def latest_checkpoint(scoped=Depends(workflow)):
        service, run_id, token = scoped
        return load_checkpoint(service, objects(), run_id, token)

    @app.post("/internal/work/reserve-call")
    def reserve(input: CallReservation, scoped=Depends(workflow)):
        service, run_id, token = scoped
        return reserve_call(service, run_id, token, input).model_dump(mode="json")

    @app.post("/internal/work/complete")
    def complete(input: Completion, scoped=Depends(workflow)):
        service, run_id, token = scoped
        return (
            WorkflowControl(service)
            .finish(run_id, token, input.success, input.error_code)
            .model_dump(mode="json")
        )

    @app.post("/internal/work/usage/{event_id}")
    def usage(event_id: str, input: UsageEventData, scoped=Depends(workflow)):
        from pydantic import TypeAdapter

        from career.domain import Identifier

        TypeAdapter(Identifier).validate_python(event_id)
        service, run_id, token = scoped
        return (
            WorkflowControl(service)
            .record_usage(run_id, token, event_id, input)
            .model_dump(mode="json")
        )

    @app.post("/internal/work/evidence/{evidence_id}")
    def evidence(evidence_id: str, input: EvidenceData, scoped=Depends(workflow)):
        service, run_id, token = scoped
        service.get("evidence", evidence_id)
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        template = service.get("resume_templates", input.document_id)
        if (
            not template
            or input.language != template.data["language"]
            or input.page > len(template.data["pages"])
        ):
            raise DomainError("INVALID_EVIDENCE", "Source document or page does not match")
        text = template.data["pages"][input.page - 1]["text"]
        if " ".join(input.excerpt.split()) not in " ".join(text.split()):
            raise DomainError(
                "UNSUPPORTED_CLAIM", "Evidence excerpt must occur in the immutable original"
            )
        old = service.get("evidence", evidence_id)
        if old and {**old.data, "user_verified": False} == {
            **input.model_dump(mode="json"),
            "user_verified": False,
        }:
            return old.model_dump(mode="json")
        return service.publish_scoped(
            run_id, token, "evidence", evidence_id, input.model_dump(mode="json")
        ).model_dump(mode="json")

    @app.post("/internal/work/jobs/{job_id}")
    def publish_job(job_id: str, input: JobData, scoped=Depends(workflow)):
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        if run.data["event"]["operation"] not in ("search", "import_url"):
            raise DomainError("INVALID_RESULT", "Discovery or URL import operation required")
        if input.canonical_url:
            validate_url(input.canonical_url)
        if "linkedin" in input.source.casefold():
            raise DomainError("SOURCE_EXCLUDED", "LinkedIn is excluded")
        if input.status == "active" and (not input.verified_at or not input.canonical_url):
            raise DomainError(
                "VERIFICATION_REQUIRED", "Active status requires source URL and verification time"
            )
        if hashlib.sha256(input.description.encode()).hexdigest() != input.content_hash:
            raise DomainError("INTEGRITY_ERROR", "Job description hash mismatch")
        data = input.model_dump(mode="json")
        data["search_tokens"] = search_tokens(" ".join([input.title, input.company or ""]))
        return service.publish_scoped(
            run_id, token, "jobs", job_id, data, mutable_job=True
        ).model_dump(mode="json")

    @app.post("/internal/work/requirements/{requirement_id}")
    def requirement(requirement_id: str, input: RequirementData, scoped=Depends(workflow)):
        service, run_id, token = scoped
        snapshot = service.get("job_snapshots", input.job_snapshot_id)
        run = service.get("workflow_runs", run_id)
        if not snapshot or run.data["event"].get("job_id") != snapshot.data["job_id"]:
            raise DomainError("INVALID_RESULT", "Requirement snapshot does not belong to this run")
        return service.publish_scoped(
            run_id, token, "requirements", requirement_id, input.model_dump(mode="json")
        ).model_dump(mode="json")

    @app.post("/internal/work/agents/{agent_id}")
    def agent(agent_id: str, input: AgentRunData, scoped=Depends(workflow)):
        service, run_id, token = scoped
        if input.run_id != run_id:
            raise DomainError("INVALID_RESULT", "Agent run does not belong to this workflow")
        return service.publish_scoped(
            run_id, token, "agent_runs", agent_id, input.model_dump(mode="json")
        ).model_dump(mode="json")

    @app.post("/internal/work/market/{insight_id}")
    def market(insight_id: str, input: MarketInsightData, scoped=Depends(workflow)):
        service, run_id, token = scoped
        return service.publish_scoped(
            run_id, token, "market_insights", insight_id, input.model_dump(mode="json")
        ).model_dump(mode="json")

    @app.post("/v1/workflows/{run_id}/dispatch", status_code=202)
    def dispatch_run(run_id: str, service=Depends(get_service)):
        from career.dispatch import dispatch

        return {"task_id": dispatch(service, run_id)}

    @app.post("/v1/retention/{collection}/advance")
    def retention(collection: str, service=Depends(get_service)):
        from career.retention import retention_step

        return retention_step(service, collection)

    @app.put("/v1/execution/kill-switch")
    def kill_switch(enabled: bool, expected_version: int, service=Depends(get_service)):
        return service.save(
            "control", "runtime", {"kill_switch": enabled}, expected_version
        ).model_dump(mode="json")

    @app.post("/internal/work/matches/{assessment_id}")
    def matches(assessment_id: str, input: MatchAssessmentData, scoped=Depends(workflow)):
        service, run_id, token = scoped
        service.get("match_assessments", assessment_id)
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        event = run.data["event"]
        snapshot = service.get("job_snapshots", input.job_snapshot_id)
        if (
            event["operation"] != "match"
            or event["job_id"] != input.job_id
            or event["profile_version"] != input.profile_version
            or not snapshot
            or snapshot.data["job_id"] != input.job_id
        ):
            raise DomainError("INVALID_RESULT", "Assessment does not match the pinned request")
        for item in input.assessments:
            for evidence_id in item.evidence_ids:
                evidence = service.get("evidence", evidence_id)
                if not evidence or not evidence.data["verified"]:
                    raise DomainError(
                        "EVIDENCE_REQUIRED", "Assessment references unverified evidence"
                    )
        result = service.publish_scoped(
            run_id, token, "match_assessments", assessment_id, input.model_dump(mode="json")
        )
        job = service.get("jobs", input.job_id)
        if job and job.data["content_hash"] == snapshot.data["content_hash"]:
            if (
                job.data.get("assessment_id") != result.id
                or job.data.get("fit_score") != input.fit_score
                or job.data.get("assessment_profile_version") != input.profile_version
                or (input.summary and job.data.get("ai_summary") != input.summary)
            ):
                service.save(
                    "jobs",
                    job.id,
                    {
                        **job.data,
                        "assessment_id": result.id,
                        "fit_score": input.fit_score,
                        "assessment_profile_version": input.profile_version,
                        **({"ai_summary": input.summary} if input.summary else {}),
                    },
                    job.version,
                )
        return result.model_dump(mode="json")

    @app.post("/internal/work/auto-draft/{job_id}")
    def auto_draft_resume(job_id: str, scoped=Depends(workflow)):
        """Opt-in draft-only CV generation enqueue after a high-fit match.

        Strictly draft-only: never auto-approves or auto-applies.
        """
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        event = run.data["event"]
        if event["operation"] != "match" or event.get("job_id") != job_id:
            raise HTTPException(403, "Matching workflow for this job is required")
        prefs_row = service.get("search_preferences", "current")
        prefs = Preferences.model_validate(prefs_row.data) if prefs_row else Preferences()
        if not prefs.auto_draft_opt_in:
            return {"enqueued": False, "reason": "OPT_IN_DISABLED"}
        assessment_key = hashlib.sha256(f"{run_id}:match".encode()).hexdigest()
        assessment = service.get("match_assessments", assessment_key)
        if not assessment or assessment.data.get("fit_score", 0) < prefs.minimum_match:
            return {"enqueued": False, "reason": "BELOW_THRESHOLD"}
        try:
            draft_run = service.request_resume(
                job_id,
                f"autodraft-{run_id}-{job_id}"[:128],
            )
        except DomainError as exc:
            if exc.code == "TEMPLATE_REQUIRED":
                return {"enqueued": False, "reason": "TEMPLATE_REQUIRED"}
            raise
        return {"enqueued": True, "run": draft_run.model_dump(mode="json")}

    @app.post("/internal/work/resume")
    def resume(metadata: str = Form(...), file: UploadFile = File(...), scoped=Depends(workflow)):
        service, run_id, token = scoped
        if file.content_type != "application/pdf":
            raise HTTPException(415, "application/pdf required")
        publication = ResumePublication.model_validate_json(metadata)
        content = file.file.read(settings.max_upload_bytes + 1)
        return publish_resume(service, objects(), run_id, token, publication, content).model_dump(
            mode="json"
        )

    @app.get("/internal/work/template")
    def worker_template(template_id: str | None = None, scoped=Depends(workflow)):
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        event = run.data["event"]
        assigned = event.get("payload", {}).get("template_id")
        if event["operation"] == "resume" and template_id not in (None, assigned):
            raise HTTPException(403, "Template is outside this generation request")
        template_id = assigned or template_id
        if not template_id:
            raise DomainError("TEMPLATE_REQUIRED", "No template is assigned to this run")
        template = service.get("resume_templates", template_id)
        if not template:
            raise HTTPException(404, "Template not found")
        content = objects().read(template.data["object_key"])
        if hashlib.sha256(content).hexdigest() != template.data["sha256"]:
            raise DomainError("INTEGRITY_ERROR", "Template integrity check failed")
        return Response(content, media_type="application/pdf")

    @app.get("/internal/work/profile-evidence")
    def profile_evidence(first: int = 100, after: str | None = None, scoped=Depends(workflow)):
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        rows, cursor = service.page("evidence", first, after)
        return {"records": [row.model_dump(mode="json") for row in rows], "next_cursor": cursor}

    @app.get("/internal/work/job")
    def work_job(scoped=Depends(workflow)):
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        job_id = run.data["event"].get("job_id")
        job = service.get("jobs", job_id) if job_id else None
        if not job:
            raise HTTPException(404, "Assigned job not found")
        return job.model_dump(mode="json")

    @app.post("/internal/work/match-request/{job_id}")
    def discovered_match(job_id: str, scoped=Depends(workflow)):
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        if run.data["event"]["operation"] not in ("search", "import_url"):
            raise HTTPException(403, "Discovery workflow required")
        return service.enqueue(
            "match", f"discovery-{run_id}-{job_id}"[:128], job_id=job_id
        ).model_dump(mode="json")

    @app.get("/internal/work/templates")
    def templates(scoped=Depends(workflow)):
        service, run_id, token = scoped
        run = service.get("workflow_runs", run_id)
        WorkflowControl.verify_lease(run.data, token)
        rows, cursor = service.page("resume_templates", 100, None)
        return {
            "records": [
                {
                    "id": row.id,
                    **{
                        key: row.data[key]
                        for key in ("language", "filename", "sha256", "page_count")
                    },
                }
                for row in rows
            ],
            "next_cursor": cursor,
        }

    @app.get("/v1/resumes/{version_id}/preview")
    def preview(version_id: str, service=Depends(get_service)):
        row = service.get("resume_versions", version_id)
        if not row:
            raise HTTPException(404, "Resume not found")
        data = ResumeVersionData.model_validate(row.data)
        content = objects().read(data.object_key)
        if hashlib.sha256(content).hexdigest() != data.sha256:
            raise DomainError("INTEGRITY_ERROR", "Resume integrity check failed")
        return Response(
            content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{data.filename}"',
                "Content-Security-Policy": "sandbox",
            },
        )

    @app.get("/v1/resumes/{version_id}/download")
    def download(version_id: str, service=Depends(get_service)):
        row = service.get("resume_versions", version_id)
        if not row:
            raise HTTPException(404, "Resume not found")
        data = ResumeVersionData.model_validate(row.data)
        if data.approval != "approved":
            raise DomainError(
                "APPROVAL_REQUIRED", "Review and approve this version before download"
            )
        content = objects().read(data.object_key)
        if hashlib.sha256(content).hexdigest() != data.sha256:
            raise DomainError("INTEGRITY_ERROR", "Resume integrity check failed")
        service.create_immutable(
            "audit_events",
            hashlib.sha256(f"download:{version_id}:{service.correlation}".encode()).hexdigest(),
            service.audit("download", "resume_versions", version_id),
        )
        return Response(
            content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{data.filename}"'},
        )

    @app.post("/v1/privacy/export", status_code=202)
    def request_export(input: PrivacyRequest, service=Depends(get_service)):
        return Privacy(service).request("export", input.idempotency_key).model_dump(mode="json")

    @app.post("/v1/evidence/{evidence_id}/confirm")
    def confirm_evidence(evidence_id: str, service=Depends(get_service)):
        row = service.get("evidence", evidence_id)
        if not row:
            raise HTTPException(404, "Evidence not found")
        data = EvidenceData.model_validate(row.data)
        data.user_verified = True
        return service.save(
            "evidence", row.id, data.model_dump(mode="json"), row.version
        ).model_dump(mode="json")

    @app.post("/v1/resumes/{version_id}/download-url")
    def signed_download(version_id: str, service=Depends(get_service)):
        row = service.get("resume_versions", version_id)
        if not row:
            raise HTTPException(404, "Resume not found")
        data = ResumeVersionData.model_validate(row.data)
        if data.approval != "approved":
            raise DomainError(
                "APPROVAL_REQUIRED", "Review and approve this version before download"
            )
        if not settings.signing_service_account:
            raise HTTPException(503, "IAM signing is not configured")
        url = objects().signed_download(
            data.object_key, data.filename, data.sha256, settings.signing_service_account
        )
        service.save(
            "audit_events",
            new_id(),
            service.audit("signed_download", "resume_versions", version_id),
        )
        return {"url": url, "expires_in_seconds": 300}

    @app.post("/v1/privacy/erase", status_code=202)
    def request_erase(input: PrivacyRequest, service=Depends(get_service)):
        if not input.confirmed:
            raise DomainError("CONFIRMATION_REQUIRED", "Explicit erasure confirmation required")
        return Privacy(service).request("erase", input.idempotency_key).model_dump(mode="json")

    @app.get("/v1/privacy/status")
    def privacy_status(p: Principal = Depends(authenticate)):
        control = repo().get(p, "control", "privacy")
        return control.model_dump(mode="json") if control else {"state": "active"}

    @app.post("/v1/privacy/exports/{operation_id}/advance")
    def export_step(operation_id: str, service=Depends(get_service)):
        return Privacy(service, objects()).export_step(operation_id).model_dump(mode="json")

    @app.get("/v1/privacy/exports/{operation_id}")
    def export_status(operation_id: str, service=Depends(get_service)):
        row = service.get("privacy_runs", operation_id)
        if not row or row.data["kind"] != "export":
            raise HTTPException(404, "Export not found")
        return row.model_dump(mode="json")

    @app.get("/v1/privacy/exports/{operation_id}/parts/{part}")
    def export_part(operation_id: str, part: int, service=Depends(get_service)):
        return Response(
            Privacy(service, objects()).export_part(operation_id, part),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="export-part-{part}.json"'},
        )

    @app.post("/internal/privacy/advance")
    def privacy_advance(scoped=Depends(worker)):
        service, scope = scoped
        privacy = Privacy(service, objects())
        if scope.purpose == "erase":
            result = privacy.erase_step(scope.resource_id)
            if result.data["state"] == "erased":
                result = privacy.erase_identity(scope.resource_id)
            return result.model_dump(mode="json")
        if scope.purpose == "export":
            return privacy.export_step(scope.resource_id).model_dump(mode="json")
        raise HTTPException(403, "Privacy capability required")

    @app.put("/v1/tenant/settings")
    def tenant_settings(input: TenantData, expected_version: int, service=Depends(get_service)):
        if input.owner_id != service.p.user_id:
            raise HTTPException(403, "Tenant owner does not match")
        return service.update_tenant_settings(
            input.model_dump(mode="json"), expected_version
        ).model_dump(mode="json")
