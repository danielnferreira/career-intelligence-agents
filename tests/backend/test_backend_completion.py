import hashlib
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from career.config import Settings
from career.domain import (
    JobFilters,
    JobSort,
    MatchAssessmentData,
    ResumePublication,
    UsageEventData,
)
from career.limits import consume_request
from career.models import Principal, now
from career.privacy import Privacy
from career.repository import AccountLocked, Conflict
from career.resumes import approve_resume, publish_resume
from career.service import DomainError, Service, search_tokens
from career.worker_auth import authenticate_worker, sign_scope, verify_scope
from career.workflows import WorkflowControl
from pydantic import ValidationError
from test_api import gql, pdf


def job(service, key="job-a", title="Technical Program Manager"):
    data = {
        "title": title,
        "description": "Synthetic description: manage a program and delivery.",
        "company": "Synthetic",
        "status": "unknown",
        "salary": None,
        "source": "manual",
        "content_hash": "a" * 64,
        "verified_at": None,
        "work_mode": "remote",
        "archived": False,
        "search_tokens": search_tokens(title),
    }
    return service.save("jobs", key, data)


def prepared(service, client):
    content = pdf()
    response = client.post(
        "/v1/templates/PT", content=content, headers={"Content-Type": "application/pdf"}
    )
    assert response.status_code == 201, response.text
    template_id = response.json()["id"]
    service.update_profile(
        {"display_name": "Synthetic", "locale": "pt-BR", "summary": "", "consent_version": "1"}, 0
    )
    job(service)
    service.create_immutable(
        "evidence", "evidence-1", {"verified": True, "document_id": template_id}
    )
    run = service.request_resume("job-a", "resume-request-001", template_id)
    claimed = WorkflowControl(service).claim(run.id)
    publication = ResumePublication(
        version_id="resume-v1",
        job_id="job-a",
        job_snapshot_id=run.data["event"]["payload"]["job_snapshot_id"],
        profile_version=1,
        template_id=template_id,
        language="PT",
        evidence_ids=["evidence-1"],
        changes=["Rephrased supported summary"],
        model_used="synthetic-test-model",
        sha256=hashlib.sha256(content).hexdigest(),
        factual_qa="passed",
        text_qa="passed",
        visual_qa="passed",
    )
    return content, run, claimed.data["claim_token"], publication


def test_typed_profile_and_immutable_profile_history(client):
    query = "mutation($x:ProfileUpdateInput!){updateProfileV2(input:$x,expectedVersion:0){record{version profileData{displayName locale}}error{code}}}"
    result = gql(
        client, query, {"x": {"displayName": "Synthetic", "locale": "pt-BR", "consentVersion": "1"}}
    )
    assert result["data"]["updateProfileV2"]["record"]["profileData"]["displayName"] == "Synthetic"
    assert "errors" not in result


def test_typed_profile_rejects_unknown_locale(client):
    result = gql(
        client,
        "mutation($x:ProfileUpdateInput!){updateProfileV2(input:$x,expectedVersion:0){error{code}}}",
        {"x": {"displayName": "Synthetic", "locale": "invalid", "consentVersion": "1"}},
    )
    assert result["data"]["updateProfileV2"]["error"]["code"] == "INVALID_INPUT"


def test_profile_history_preserved(service):
    service.update_profile({"display_name": "First", "consent_version": "1"}, 0)
    service.update_profile({"display_name": "Second", "consent_version": "1"}, 1)
    assert service.get("profile_versions", "1").data["display_name"] == "First"
    assert service.get("profile_versions", "2").data["display_name"] == "Second"


def test_filters_search_sort_and_query_bound_cursor(service):
    job(service, "a", "Delivery Manager")
    job(service, "b", "Technical Program Manager")
    job(service, "c", "Delivery Lead")
    filters = JobFilters(search="delivery", work_mode="remote")
    rows, cursor = service.jobs_page(1, None, filters, JobSort.TITLE)
    assert [r.id for r in rows] == ["c"]
    rows, last = service.jobs_page(1, cursor, filters, JobSort.TITLE)
    assert [r.id for r in rows] == ["a"] and last is None
    with pytest.raises(DomainError):
        service.jobs_page(1, cursor, JobFilters(search="manager"), JobSort.TITLE)


def test_typed_job_graphql_filters(client, service):
    job(service)
    result = gql(
        client,
        '{jobs(filter:{search:"program",workMode:"remote"},sort:TITLE){nodes{jobData{title status salary{minimum}}}}}',
    )
    assert result["data"]["jobs"]["nodes"][0]["jobData"]["status"] == "UNKNOWN"


def test_distributed_request_rate_is_shared_and_atomic(service, repo, monkeypatch):
    monkeypatch.setenv("AV_REQUESTS_PER_MINUTE", "5")
    instances = [Service(repo, service.p, f"instance-{i}", False) for i in range(12)]

    def consume(instance):
        try:
            consume_request(instance)
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(consume, instances))
    assert sum(results) == 5


def test_pending_quota_and_cancel_releases_slot(service, monkeypatch):
    service.settings.max_pending_runs = 1
    first = service.enqueue("search", "pending-request-001")
    with pytest.raises(DomainError, match="quota"):
        service.enqueue("search", "pending-request-002")
    service.run_action(first.id, "cancel", first.version)
    assert service.enqueue("search", "pending-request-002").data["state"] == "queued"


def test_worker_concurrency_and_stale_lease(service):
    service.settings.max_concurrent_runs = 1
    one = service.enqueue("search", "concurrent-request-one")
    two = service.enqueue("search", "concurrent-request-two")
    control = WorkflowControl(service)
    claimed = control.claim(one.id)
    assert "claim_token" not in service.get("workflow_runs", one.id).data
    with pytest.raises(DomainError, match="concurrent"):
        control.claim(two.id)
    with pytest.raises(DomainError, match="lease"):
        control.finish(one.id, "incorrect-token", True)
    control.finish(one.id, claimed.data["claim_token"], True)
    assert control.claim(two.id).data["state"] == "running"


def test_cancelled_worker_cannot_publish_success(service):
    run = service.enqueue("search", "cancel-running-request")
    control = WorkflowControl(service)
    claimed = control.claim(run.id)
    latest = service.get("workflow_runs", run.id)
    service.run_action(run.id, "cancel", latest.version)
    result = control.finish(run.id, claimed.data["claim_token"], True)
    assert result.data["state"] == "cancelled"


def test_expired_lease_is_recovered_and_old_worker_is_rejected(service):
    run = service.enqueue("search", "expired-lease-request")
    control = WorkflowControl(service)
    claimed = control.claim(run.id)
    current = service.get("workflow_runs", run.id)
    service.save(
        "workflow_runs",
        run.id,
        {**current.data, "lease_expires_at": (now() - timedelta(seconds=1)).isoformat()},
    )
    newer = control.claim(run.id)
    assert newer.data["attempts"] == 2
    with pytest.raises(DomainError):
        control.finish(run.id, claimed.data["claim_token"], True)


def test_tokens_are_reserved_before_execution(service):
    service.settings.daily_token_limit = 1
    run = service.enqueue("search", "token-reservation-request")
    with pytest.raises(DomainError, match="token"):
        WorkflowControl(service).claim(run.id)


def test_usage_events_idempotent_and_budgeted(service):
    run = service.enqueue("search", "usage-request-001")
    control = WorkflowControl(service)
    token = control.claim(run.id).data["claim_token"]
    usage = UsageEventData(
        run_id=run.id,
        agent="synthetic",
        model="synthetic-model",
        input_tokens=10,
        output_tokens=5,
        estimated_cost_usd=0.001,
        latency_ms=100,
        success=True,
    )
    first = control.record_usage(run.id, token, "event-001", usage)
    assert control.record_usage(run.id, token, "event-001", usage).id == first.id
    assert service.get("workflow_runs", run.id).data["used_tokens"] == 15
    with pytest.raises(Conflict):
        control.record_usage(
            run.id, token, "event-001", usage.model_copy(update={"input_tokens": 20})
        )


def test_resume_versions_immutable_qa_and_approval_gate(service, client):
    content, run, token, result = prepared(service, client)
    first = publish_resume(service, client.test_objects, run.id, token, result, content)
    second = publish_resume(
        service,
        client.test_objects,
        run.id,
        token,
        result.model_copy(update={"version_id": "resume-v2"}),
        content,
    )
    assert first.data["filename"] == second.data["filename"] == "CV_Candidate_2026_PT.pdf"
    assert first.data["object_key"] != second.data["object_key"]
    assert client.get(f"/v1/resumes/{first.id}/download").status_code == 409
    assert client.get(f"/v1/resumes/{first.id}/preview").content == content
    approve_resume(service, first.id, first.version)
    assert client.get(f"/v1/resumes/{first.id}/download").content == content
    replay = publish_resume(service, client.test_objects, run.id, token, result, content)
    assert replay.data["approval"] == "approved"
    with pytest.raises(Conflict):
        publish_resume(
            service,
            client.test_objects,
            run.id,
            token,
            result.model_copy(update={"changes": ["Different version contents"]}),
            content,
        )


def test_resume_rejects_unproven_claims_and_changed_snapshot(service, client):
    content, run, token, result = prepared(service, client)
    with pytest.raises(DomainError, match="verified"):
        publish_resume(
            service,
            client.test_objects,
            run.id,
            token,
            result.model_copy(update={"evidence_ids": ["invented-certification"]}),
            content,
        )
    with pytest.raises(DomainError, match="pinned"):
        publish_resume(
            service,
            client.test_objects,
            run.id,
            token,
            result.model_copy(update={"profile_version": 99}),
            content,
        )


def test_resume_cannot_publish_after_cancel(service, client):
    content, run, token, result = prepared(service, client)
    current = service.get("workflow_runs", run.id)
    service.run_action(run.id, "cancel", current.version)
    with pytest.raises(DomainError, match="lease"):
        publish_resume(service, client.test_objects, run.id, token, result, content)


def test_match_score_requires_explained_evidence():
    data = {
        "job_id": "job-a",
        "job_snapshot_id": "snapshot",
        "profile_version": 1,
        "weights_version": "1",
        "confidence": 0.8,
        "fit_score": 90,
        "assessments": [
            {
                "requirement_id": "req",
                "status": "met",
                "score": 1,
                "weight": 1,
                "evidence_ids": [],
                "rationale": "Synthetic",
            }
        ],
    }
    with pytest.raises(ValidationError):
        MatchAssessmentData.model_validate(data)
    data["assessments"][0]["evidence_ids"] = ["evidence-1"]
    with pytest.raises(ValidationError):
        MatchAssessmentData.model_validate(data)


def test_privacy_export_complete_and_integrity(service, client):
    service.update_profile({"display_name": "Synthetic", "consent_version": "1"}, 0)
    privacy = Privacy(service, client.test_objects)
    operation = privacy.request("export", "export-request-001")
    for _ in range(80):
        operation = privacy.export_step(operation.id)
        if operation.data["state"] == "completed":
            break
    assert operation.data["state"] == "completed"
    all_records = [
        json.loads(privacy.export_part(operation.id, i))
        for i in range(len(operation.data["parts"]))
    ]
    assert any(item["collection"] == "profiles" for item in all_records)
    part = operation.data["parts"][0]
    client.test_objects.objects[part["key"]] = b"tampered"
    with pytest.raises(DomainError, match="integrity"):
        privacy.export_part(operation.id, 0)


def test_erasure_is_scoped_resumable_and_fences_writes(service, client, repo):
    job(service)
    other = Service(repo, Principal(user_id="other", tenant_id="other"), "test", False)
    job(other)
    prefix = f"staging/tenants/{service.p.tenant_id}/"
    client.test_objects.put_original(prefix + "originals/a.pdf", b"synthetic")
    client.test_objects.put_original("staging/tenants/other/originals/a.pdf", b"other")
    privacy = Privacy(service, client.test_objects)
    operation = privacy.request("erase", "erase-request-001")
    with pytest.raises(AccountLocked):
        service.save("jobs", "late-write", {})
    for _ in range(10):
        status = privacy.erase_step(operation.id)
        if status.data["state"] == "erased":
            break
    assert status.data["state"] == "erased"
    assert repo.list(service.p, "jobs", "", 100) == []
    assert other.get("jobs", "job-a") is not None
    assert not any(key.startswith(prefix) for key in client.test_objects.objects)
    assert "staging/tenants/other/originals/a.pdf" in client.test_objects.objects


def test_erasure_waits_for_active_upload(service, client):
    token = service.begin_upload()
    privacy = Privacy(service, client.test_objects)
    operation = privacy.request("erase", "erase-request-002")
    with pytest.raises(DomainError, match="in-flight"):
        privacy.erase_step(operation.id)
    service.end_upload(token)
    privacy.erase_step(operation.id)


def test_signed_worker_capability_is_bounded_and_tamper_proof(service, monkeypatch):
    monkeypatch.setenv("AV_WORK_SIGNING_SECRET", secrets.token_hex(32))
    settings = Settings()
    ticket = sign_scope(settings, service.p, "run-001", "workflow")
    assert verify_scope(settings, ticket).tenant_id == service.p.tenant_id
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        verify_scope(settings, ticket[:-1] + ("a" if ticket[-1] != "a" else "b"))


def test_worker_endpoints_fail_closed_without_service_identity(client):
    response = client.post("/internal/work/claim")
    assert response.status_code == 503


def test_worker_capability_can_only_claim_assigned_run(client, service, monkeypatch):
    monkeypatch.setenv("AV_WORK_SIGNING_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("AV_KILL_SWITCH", "false")
    settings = Settings()
    run = service.enqueue("search", "worker-api-request-001")
    ticket = sign_scope(settings, service.p, run.id, "workflow")
    # The app settings are deliberately immutable: build a new app with explicit test dependencies.
    from career.app import create_app
    from career.auth import authenticate
    from fastapi.testclient import TestClient

    app = create_app()
    app.dependency_overrides[authenticate] = lambda: service.p
    app.dependency_overrides[authenticate_worker] = lambda: None
    with TestClient(app) as worker:
        result = worker.post("/internal/work/claim", headers={"X-Work-Ticket": ticket})
        assert result.status_code == 200, result.text
        assert result.json()["run"]["id"] == run.id
        assert (
            worker.post(
                "/internal/work/claim", headers={"X-Work-Ticket": ticket + "changed"}
            ).status_code
            == 403
        )


def test_production_rejects_auth_emulator_and_unsafe_cors(monkeypatch):
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
    with pytest.raises(ValidationError):
        Settings(
            namespace="production",
            require_pdf_sandbox=True,
            allowed_origins=["https://example.test"],
        )
