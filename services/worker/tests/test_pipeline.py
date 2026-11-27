"""Synthetic API → LangGraph → renderer → QA → private storage integration."""

import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from career_worker.client import Settings as WorkerSettings
from career_worker.client import WorkClient
from fastapi.testclient import TestClient
from pydantic import SecretStr


def load_test_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("language", ["PT", "EN"])
def test_real_graph_and_pdf_publication(monkeypatch, language):
    root = Path(__file__).resolve().parents[3]
    api_test = load_test_module("api_fixtures", root / "tests/backend/conftest.py")
    fixtures = load_test_module("document_fixtures", root / "services/documents/tests/conftest.py")
    import career.app as api_module
    import pymupdf
    from agents_runtime.schemas.workflow import UsageTelemetry
    from career.app import create_app
    from career.auth import authenticate
    from career.config import Settings
    from career.models import Principal
    from career.service import Service
    from career.worker_auth import authenticate_worker, sign_scope
    from career_worker import pipeline
    from career_worker.documents import source_evidence
    from documents_service import CVLanguage, render_cv_pdf

    document = fixtures.build_synthetic_cv(CVLanguage(language))
    original = render_cv_pdf(document, allow_unpatched_base_preview=True)
    repo, objects = api_test.MemoryRepository(), api_test.MemoryStorage()
    monkeypatch.setenv("AV_KILL_SWITCH", "false")
    monkeypatch.setenv("AV_WORK_SIGNING_SECRET", "synthetic-capability-secret-for-tests-only")
    monkeypatch.setenv("AV_REQUIRE_PDF_SANDBOX", "false")
    monkeypatch.setattr(api_module, "repository", lambda: repo)
    monkeypatch.setattr(api_module, "storage", lambda: objects)
    app = create_app()
    principal = Principal(user_id="synthetic-user", tenant_id="synthetic-tenant")
    app.dependency_overrides[authenticate] = lambda: principal
    app.dependency_overrides[authenticate_worker] = lambda: None
    service = Service(repo, principal, "synthetic-integration", False)
    service.update_profile(
        {
            "display_name": "Synthetic Candidate",
            "consent_version": "synthetic-v1",
            "locale": "pt-BR" if language == "PT" else "en",
        },
        0,
    )
    description = "Delivery management with verified experience in complex technology programmes."
    job = service.save(
        "jobs",
        "synthetic-job",
        {
            "title": "Delivery Manager",
            "company": "Example Company",
            "description": description,
            "content_hash": hashlib.sha256(description.encode()).hexdigest(),
            "source": "manual",
            "status": "unknown",
        },
    )
    with TestClient(app, base_url="https://api.example.com") as http:
        uploaded = http.post(
            f"/v1/templates/{language}",
            content=original,
            headers={"content-type": "application/pdf"},
        )
        assert uploaded.status_code == 201, uploaded.text
        template = uploaded.json()
        run = service.request_resume(job.id, "synthetic-resume-request", template["id"])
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
        monkeypatch.setattr(
            "career_worker.client.fetch_id_token", lambda *args: "synthetic-test-identity"
        )
        claim = client.claim()
        with pymupdf.open(stream=original, filetype="pdf") as pdf:
            pages = [page.get_text() for page in pdf]
        evidence = source_evidence(
            client.event, template["id"], pages, document.full_name, language
        )
        original_summary = document.summary_paragraphs[0]
        proposed_summary = original_summary.replace(
            "Software Engineering, Portfolio Management",
            "Portfolio Management, Software Engineering",
        ).replace(
            "Engenharia de Software, Gestão de Portfólio",
            "Gestão de Portfólio, Engenharia de Software",
        )
        assert proposed_summary != original_summary

        class SyntheticProvider:
            def __init__(self, unused):
                self.provider = SimpleNamespace(
                    config=SimpleNamespace(routing=SimpleNamespace(pro_model="synthetic-model"))
                )

            def generate_structured(self, *, response_schema, context, **kwargs):
                if response_schema.__name__ == "CVDocumentModel":
                    parsed = document
                elif response_schema.__name__ == "JobIntelligence":
                    parsed = response_schema(
                        job_id=job.id, role_normalized="Delivery Manager", language=language.lower()
                    )
                elif response_schema.__name__ == "CVPatch":
                    parsed = response_schema(
                        patch_set_id="synthetic-patch",
                        tenant_id=principal.tenant_id,
                        job_id=job.id,
                        base_cv_id=template["id"],
                        target_language=language.lower(),
                        target_filename=template["data"]["filename"],
                        items=[
                            {
                                "patch_id": "patch-1",
                                "section": "summary",
                                "operation": "rephrase",
                                "original_text": original_summary,
                                "proposed_text": proposed_summary,
                                "evidence_ids": [evidence.items[0].evidence_id],
                                "rationale": "Preserve verified summary for review",
                            }
                        ],
                    )
                else:
                    parsed = response_schema.model_validate(
                        {"additional_findings": [], "uncertain_items": []}
                    )
                telemetry = UsageTelemetry(
                    run_id=run.id,
                    tenant_id=principal.tenant_id,
                    correlation_id="synthetic",
                    workflow_name="resume",
                    agent_name=context.agent_name,
                    model_name="synthetic",
                )
                return SimpleNamespace(parsed=parsed, telemetry=telemetry)

        monkeypatch.setattr(pipeline, "ApiProvider", SyntheticProvider)
        pipeline.execute_profile_work(client, claim)
        versions = repo.list(principal, "resume_versions", "", 10)
        assert len(versions) == 1
        version = versions[0]
        assert objects.objects[template["data"]["object_key"]] == original
        assert version.data["diff_segments"][0]["base_text"] == original_summary
        assert version.data["diff_segments"][0]["tailored_text"] == proposed_summary
        assert objects.objects[version.data["object_key"]] != original
        assert http.get(f"/v1/resumes/{version.id}/download").status_code == 409
        assert http.get(f"/v1/resumes/{version.id}/preview").status_code == 200
        response = http.post(
            "/graphql",
            json={
                "query": "mutation($id: ID!) { approveTailoredResume(resumeVersionId: $id) { approvalStatus } }",
                "variables": {"id": version.id},
            },
        ).json()
        assert "errors" not in response, response
        response = http.get(f"/v1/resumes/{version.id}/download")
        assert response.status_code == 200
        assert (
            response.headers["content-disposition"]
            == f'attachment; filename="CV_Candidate_2026_{language}.pdf"'
        )
        assert repo.list(principal, "checkpoints", "", 100)
