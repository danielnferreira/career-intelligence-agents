import io
import secrets
from datetime import timedelta

import pytest
from career.dispatch import dispatch
from career.documents import validate_pdf
from career.models import Entity, now
from career.retention import retention_step
from career.service import DomainError
from career.workflows import WorkflowControl
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject
from test_api import gql, pdf


def test_pdf_rejects_javascript_inside_page_annotation():
    reader = PdfReader(io.BytesIO(pdf()))
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    annotation = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Link"),
            NameObject("/A"): DictionaryObject(
                {
                    NameObject("/S"): NameObject("/JavaScript"),
                    NameObject("/JS"): TextStringObject("app.alert('synthetic')"),
                }
            ),
        }
    )
    writer.pages[0][NameObject("/Annots")] = ArrayObject([annotation])
    stream = io.BytesIO()
    writer.write(stream)
    with pytest.raises(ValueError):
        validate_pdf(stream.getvalue())


def test_retention_only_deletes_expired_activity(service):
    expired = Entity(id="expired", created_at=now() - timedelta(days=400), data={"success": True})
    current = Entity(id="recent", data={"success": True})
    service.repo.atomic(service.p, "usage_events", expired.id, lambda _: expired, {})
    service.repo.atomic(service.p, "usage_events", current.id, lambda _: current, {})
    original = Entity(
        id="original", created_at=now() - timedelta(days=400), data={"immutable": True}
    )
    service.repo.atomic(service.p, "resume_templates", original.id, lambda _: original, {})
    result = retention_step(service, "usage_events")
    assert result["deleted"] == 1
    assert service.get("usage_events", "expired") is None
    assert service.get("usage_events", "recent") is not None
    assert service.get("resume_templates", "original") is not None


def test_dispatch_is_idempotent_and_uses_official_identity(service, monkeypatch):
    from career.config import Settings

    monkeypatch.setenv("AV_WORK_SIGNING_SECRET", secrets.token_hex(32))
    settings = Settings(
        tasks_location="southamerica-east1",
        tasks_queue="synthetic",
        worker_url="https://synthetic.example.com/work",
        worker_audience="https://synthetic.example.com",
        tasks_service_account="synthetic@your-gcp-project-id.iam.gserviceaccount.com",
    )
    service.settings = settings

    class Tasks:
        def __init__(self):
            self.calls = []

        def queue_path(self, project, location, queue):
            return f"projects/{project}/locations/{location}/queues/{queue}"

        def create_task(self, request, timeout):
            self.calls.append(request)

    client = Tasks()
    run = service.enqueue("search", "dispatch-request-001")
    first = dispatch(service, run.id, client=client)
    second = dispatch(service, run.id, client=client)
    assert first == second and len(client.calls) == 1
    assert client.calls[0]["task"]["http_request"]["oidc_token"]["service_account_email"].endswith(
        "@your-gcp-project-id.iam.gserviceaccount.com"
    )


def test_kill_switch_stops_new_claims_and_heartbeats(service):
    run = service.enqueue("search", "kill-switch-request")
    control = WorkflowControl(service)
    token = control.claim(run.id).data["claim_token"]
    service.save("control", "runtime", {"kill_switch": True}, 0)
    with pytest.raises(DomainError):
        control.heartbeat(run.id, token)
    with pytest.raises(DomainError):
        service.enqueue("search", "kill-switch-another")


def test_query_budget_counts_variables_aliases_and_fragments(client):
    query = "query($n:Int!){a:jobs(first:$n){...P}b:jobs(first:$n){...P}}fragment P on Page{nodes{data}}"
    result = gql(client, query, {"n": 60})
    assert result["errors"][0]["extensions"]["code"] == "QUERY_COMPLEXITY"
    assert "errors" not in gql(client, query, {"n": 20})
