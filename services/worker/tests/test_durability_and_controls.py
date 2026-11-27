"""Tests for worker durability/retry, user threshold, auto-draft opt-in, error codes, and heartbeat."""

import hashlib
import importlib.util
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from agents_runtime.providers.base import (
    KillSwitchActiveError,
    ProviderError,
    ProviderTimeoutError,
    QuotaExceededError,
    SchemaValidationError,
)
from career_worker.app import classify_error_code
from career_worker.client import ApiError, LeaseHeartbeat, WorkClient
from career_worker.client import Settings as WorkerSettings
from fastapi.testclient import TestClient
from pydantic import SecretStr


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _setup_match_env(monkeypatch, *, minimum_match: int, auto_draft_opt_in: bool):
    root = Path(__file__).resolve().parents[3]
    api_test = _load_module("api_fixtures_dur", root / "tests/backend/conftest.py")
    doc_fixtures = _load_module("doc_fixtures_dur", root / "services/documents/tests/conftest.py")
    import career.app as api_module
    from career.app import create_app
    from career.auth import authenticate
    from career.config import Settings
    from career.models import Preferences, Principal
    from career.service import Service
    from career.worker_auth import authenticate_worker, sign_scope
    from documents_service import CVLanguage, render_cv_pdf

    document = doc_fixtures.build_synthetic_cv(CVLanguage.EN)
    original = render_cv_pdf(document, allow_unpatched_base_preview=True)
    repo, objects = api_test.MemoryRepository(), api_test.MemoryStorage()
    monkeypatch.setenv("AV_KILL_SWITCH", "false")
    monkeypatch.setenv("AV_WORK_SIGNING_SECRET", "synthetic-capability-secret-for-tests-only")
    monkeypatch.setenv("AV_REQUIRE_PDF_SANDBOX", "false")
    monkeypatch.setattr(api_module, "repository", lambda: repo)
    monkeypatch.setattr(api_module, "storage", lambda: objects)
    app = create_app()
    principal = Principal(user_id="u-dur", tenant_id="t-dur")
    app.dependency_overrides[authenticate] = lambda: principal
    app.dependency_overrides[authenticate_worker] = lambda: None
    service = Service(repo, principal, "corr-dur", False)
    service.update_profile(
        {"display_name": "Synthetic Candidate", "consent_version": "v1", "locale": "en"}, 0
    )
    service.update_preferences(
        Preferences(minimum_match=minimum_match, auto_draft_opt_in=auto_draft_opt_in).model_dump(
            mode="json"
        ),
        0,
    )
    desc = "Technical Program Manager leading GCP and Python delivery programs."
    job = service.save(
        "jobs",
        "job-dur-1",
        {
            "title": "Senior TPM",
            "company": "ExampleCo",
            "description": desc,
            "content_hash": hashlib.sha256(desc.encode()).hexdigest(),
            "source": "manual",
            "status": "unknown",
        },
    )
    return app, repo, principal, service, document, original, job, Settings, sign_scope


def test_matching_retry_after_partial_failure_reuses_checkpoints_without_reinvoking_ai(
    monkeypatch,
):
    from agents_runtime.schemas.workflow import UsageTelemetry
    from career_worker import pipeline

    app, repo, principal, service, document, original, job, Settings, sign_scope = _setup_match_env(
        monkeypatch, minimum_match=70, auto_draft_opt_in=False
    )
    ai_calls: list[str] = []

    with TestClient(app, base_url="https://api.example.com") as http:
        up = http.post(
            "/v1/templates/EN", content=original, headers={"content-type": "application/pdf"}
        )
        assert up.status_code == 201
        run = service.enqueue("match", "match-dur-retry", job_id=job.id)
        ticket = sign_scope(Settings(), principal, run.id, "workflow")
        client = WorkClient(
            WorkerSettings(
                api_url="https://api.example.com",
                api_audience="https://api.example.com",
                audience="https://worker.example.com",
            ),
            SecretStr(ticket),
        )
        client.http.close()
        client.http = http
        monkeypatch.setattr("career_worker.client.fetch_id_token", lambda *a: "test-token")
        claim = client.claim()
        import pymupdf
        from career_worker.documents import source_evidence

        with pymupdf.open(stream=original, filetype="pdf") as pdf:
            pages = [page.get_text() for page in pdf]
        ev_id = (
            source_evidence(client.event, up.json()["id"], pages, document.full_name, "EN")
            .items[0]
            .evidence_id
        )

        class CountingProvider:
            def __init__(self, _client):
                self.provider = SimpleNamespace(
                    config=SimpleNamespace(routing=SimpleNamespace(pro_model="synthetic"))
                )

            def generate_structured(self, *, response_schema, context, **kwargs):
                ai_calls.append(context.agent_name)
                if response_schema.__name__ == "CVDocumentModel":
                    parsed = document
                elif response_schema.__name__ == "JobIntelligence":
                    parsed = response_schema(
                        job_id=job.id, role_normalized="Senior TPM", language="en"
                    )
                else:
                    parsed = response_schema.model_validate(
                        {
                            "assessments": [
                                {
                                    "requirement": "GCP",
                                    "category": "skill",
                                    "weight": 3.0,
                                    "status": "met",
                                    "score": 1.0,
                                    "evidence_ids": [ev_id],
                                    "rationale": "Matched cloud delivery",
                                },
                                {
                                    "requirement": "Rust",
                                    "category": "skill",
                                    "weight": 1.0,
                                    "status": "unmet",
                                    "score": 0.0,
                                    "evidence_ids": [],
                                    "rationale": "No Rust evidence",
                                },
                            ]
                        }
                    )
                telemetry = UsageTelemetry(
                    run_id=run.id,
                    tenant_id=principal.tenant_id,
                    correlation_id="corr-dur",
                    workflow_name="match",
                    agent_name=context.agent_name,
                    model_name="synthetic",
                )
                return SimpleNamespace(parsed=parsed, telemetry=telemetry)

        monkeypatch.setattr(pipeline, "ApiProvider", CountingProvider)

        # Simulate a transient failure during external publication on attempt 1
        real_publish = pipeline.publish_match
        fail_once = {"failed": False}

        def flaky_publish(c, ev, snap, rep):
            if not fail_once["failed"]:
                fail_once["failed"] = True
                raise ApiError("API_HTTP_503", 503)
            return real_publish(c, ev, snap, rep)

        monkeypatch.setattr(pipeline, "publish_match", flaky_publish)

        with pytest.raises(ApiError):
            pipeline.execute_profile_work(client, claim)

        first_attempt_calls = list(ai_calls)
        assert first_attempt_calls == ["job_intelligence", "matching_gap"]

        # Attempt 2 retries after partial failure: ZERO additional AI calls!
        pipeline.execute_profile_work(client, claim)
        assert ai_calls == first_attempt_calls

        # Verify match was published with unmet -> gap mapping and user's threshold (70)
        matches = repo.list(principal, "match_assessments", "", 10)
        assert len(matches) == 1
        statuses = {a["status"] for a in matches[0].data["assessments"]}
        assert "gap" in statuses and "unmet" not in statuses
        assert matches[0].data["fit_score"] == pytest.approx(75.0, abs=0.1)


@pytest.mark.parametrize("auto_draft_opt_in", [True, False])
def test_auto_draft_opt_in_enqueues_draft_only_when_enabled_and_above_user_threshold(
    monkeypatch, auto_draft_opt_in: bool
):
    from agents_runtime.schemas.workflow import UsageTelemetry
    from career_worker import pipeline

    app, repo, principal, service, document, original, job, Settings, sign_scope = _setup_match_env(
        monkeypatch, minimum_match=70, auto_draft_opt_in=auto_draft_opt_in
    )

    with TestClient(app, base_url="https://api.example.com") as http:
        up = http.post(
            "/v1/templates/EN", content=original, headers={"content-type": "application/pdf"}
        )
        assert up.status_code == 201
        run = service.enqueue("match", f"match-opt-{auto_draft_opt_in}", job_id=job.id)
        ticket = sign_scope(Settings(), principal, run.id, "workflow")
        client = WorkClient(
            WorkerSettings(
                api_url="https://api.example.com",
                api_audience="https://api.example.com",
                audience="https://worker.example.com",
            ),
            SecretStr(ticket),
        )
        client.http.close()
        client.http = http
        monkeypatch.setattr("career_worker.client.fetch_id_token", lambda *a: "test-token")
        claim = client.claim()
        import pymupdf
        from career_worker.documents import source_evidence

        with pymupdf.open(stream=original, filetype="pdf") as pdf:
            pages = [page.get_text() for page in pdf]
        ev_id = (
            source_evidence(client.event, up.json()["id"], pages, document.full_name, "EN")
            .items[0]
            .evidence_id
        )

        class HighFitProvider:
            def __init__(self, _client):
                self.provider = SimpleNamespace(
                    config=SimpleNamespace(routing=SimpleNamespace(pro_model="synthetic"))
                )

            def generate_structured(self, *, response_schema, context, **kwargs):
                if response_schema.__name__ == "CVDocumentModel":
                    parsed = document
                elif response_schema.__name__ == "JobIntelligence":
                    parsed = response_schema(
                        job_id=job.id, role_normalized="Senior TPM", language="en"
                    )
                else:
                    # 75.0 >= user's configured minimum_match=70 (even though < hardcoded 80!)
                    parsed = response_schema.model_validate(
                        {
                            "assessments": [
                                {
                                    "requirement": "GCP",
                                    "category": "skill",
                                    "weight": 3.0,
                                    "status": "met",
                                    "score": 1.0,
                                    "evidence_ids": [ev_id],
                                    "rationale": "Matched",
                                },
                                {
                                    "requirement": "Go",
                                    "category": "skill",
                                    "weight": 1.0,
                                    "status": "unmet",
                                    "score": 0.0,
                                    "evidence_ids": [],
                                    "rationale": "Missing",
                                },
                            ]
                        }
                    )
                telemetry = UsageTelemetry(
                    run_id=run.id,
                    tenant_id=principal.tenant_id,
                    correlation_id="corr-opt",
                    workflow_name="match",
                    agent_name=context.agent_name,
                    model_name="synthetic",
                )
                return SimpleNamespace(parsed=parsed, telemetry=telemetry)

        monkeypatch.setattr(pipeline, "ApiProvider", HighFitProvider)
        pipeline.execute_profile_work(client, claim)

        runs = repo.list(principal, "workflow_runs", "", 20)
        resume_runs = [r for r in runs if r.data["event"]["operation"] == "resume"]
        if auto_draft_opt_in:
            assert len(resume_runs) == 1
            assert resume_runs[0].data["state"] == "queued"
            # Draft-only: no auto-approved resume versions or applications created
            assert repo.list(principal, "resume_versions", "", 10) == []
            assert repo.list(principal, "applications", "", 10) == []
        else:
            assert resume_runs == []


def test_actionable_error_codes_never_leak_pii():
    assert classify_error_code(ValueError("FACT_QA_BLOCKED")) == "QA_BLOCKED"
    assert classify_error_code(ValueError("DOCUMENT_QA_BLOCKED")) == "QA_BLOCKED"
    assert classify_error_code(ValueError("SOURCE_LANGUAGE_MISMATCH")) == "EXTRACTION_INVALID"
    assert classify_error_code(ValueError("CANCELLED")) == "CANCELLED"
    assert classify_error_code(KillSwitchActiveError()) == "KILL_SWITCH_ACTIVE"
    assert classify_error_code(QuotaExceededError()) == "QUOTA_EXCEEDED"
    assert classify_error_code(ProviderTimeoutError()) == "TIMEOUT"
    assert classify_error_code(SchemaValidationError("bad json")) == "SCHEMA_VALIDATION_FAILED"
    assert classify_error_code(ProviderError("503 upstream")) == "PROVIDER_ERROR"
    # Arbitrary error containing PII falls back safely to PIPELINE_FAILED
    assert classify_error_code(ValueError("secret@example.com failed")) == "PIPELINE_FAILED"


def test_lease_heartbeat_propagates_cancellation_and_stops_cleanly():
    class _FakeClient:
        def __init__(self):
            import threading

            self.cancelled = threading.Event()
            self.calls = 0

        def heartbeat(self):
            self.calls += 1
            if self.calls >= 2:
                self.cancelled.set()
                return {"data": {"state": "cancel_requested"}}
            return {"data": {"state": "running"}}

    fake = _FakeClient()
    with LeaseHeartbeat(fake, interval_seconds=0.01) as hb:
        deadline = time.monotonic() + 1.0
        while not fake.cancelled.is_set() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert fake.cancelled.is_set()
    assert hb._thread is not None and not hb._thread.is_alive()
