import re
from pathlib import Path

import pytest
from career.applications import confirm_manual
from career.graphql import schema
from career.models import Principal, now
from career.service import Service
from graphql import parse, validate


def test_all_frontend_documents_validate():
    source = Path("apps/web/src/lib/graphql/queries.ts").read_text(encoding="utf-8")
    documents = re.findall(r"/\* GraphQL \*/\s*`(.*?)`", source, re.S)
    assert len(documents) >= 13
    for document in documents:
        assert not validate(schema._schema, parse(document))


def test_manual_submission_requires_dedicated_confirmation(client, service):
    service.save("jobs", "job", {"status": "unknown"})
    response = client.post(
        "/graphql",
        json={
            "query": """mutation {
      updateApplicationStage(jobId: "job", stage: APPLIED_MANUALLY) { id }
    }"""
        },
    ).json()
    assert response["errors"][0]["extensions"]["code"] == "MANUAL_CONFIRMATION_REQUIRED"
    assert service.get("applications", "job") is None
    query = """mutation($input: ManualApplicationInput!) {
      confirmManualApplication(input: $input) { id stage }
    }"""
    values = {
        "jobId": "job",
        "externalSubmissionUrl": "https://example.com/submitted",
        "submittedAtIso": now().isoformat(),
    }
    response = client.post("/graphql", json={"query": query, "variables": {"input": values}}).json()
    assert response["errors"][0]["extensions"]["code"] == "MANUAL_CONFIRMATION_REQUIRED"
    values["confirmed"] = True
    response = client.post("/graphql", json={"query": query, "variables": {"input": values}}).json()
    assert "errors" not in response
    assert response["data"]["confirmManualApplication"]["stage"] == "APPLIED_MANUALLY"
    assert (
        service.get("applications", "job").data["external_submission_url"]
        == values["externalSubmissionUrl"]
    )


def test_confirmation_cannot_access_other_tenant(service):
    service.save("jobs", "job", {"status": "unknown"})
    other = Service(service.repo, Principal(user_id="other", tenant_id="other"), "test", False)
    with pytest.raises(Exception, match="Job not found"):
        confirm_manual(other, "job", "https://example.com", now(), True, None, "")


def test_empty_portal_is_honest(client):
    result = client.post(
        "/graphql",
        json={
            "query": """query {
      dashboardSummary { activeVerifiedJobs pipelineCounts priorityOpportunities { id } }
      aiUsage { estimatedSpendUsd billedSpendUsd monthlyBudgetUsd }
      opportunities { id }
    }"""
        },
    ).json()
    assert "errors" not in result
    assert result["data"]["opportunities"] == []
    assert result["data"]["aiUsage"] == {
        "estimatedSpendUsd": 0,
        "billedSpendUsd": None,
        "monthlyBudgetUsd": None,
    }
