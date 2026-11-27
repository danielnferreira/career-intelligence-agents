"""Backend tests for retention sync (Pendência B) and profile-version dashboard metrics (Pendência D)."""

import hashlib

from career.models import Preferences


def test_retention_days_synced_transactionally_between_preferences_and_tenant_settings(
    client, repo, service
):
    principal = service.p
    service.update_profile(
        {"display_name": "Test User", "consent_version": "v1", "locale": "pt-BR"}, 0
    )

    # 1. Updating SearchPreferences via GraphQL syncs tenants/settings.retention_days
    res = client.post(
        "/graphql",
        json={
            "query": """
            mutation($input: JSON!, $v: Int!) {
                updateSearchPreferences(input: $input, expectedVersion: $v) {
                    record { version data }
                    error { code message }
                }
            }
            """,
            "variables": {
                "input": Preferences(retention_days=90, minimum_match=75).model_dump(mode="json"),
                "v": 0,
            },
        },
    ).json()
    assert res["data"]["updateSearchPreferences"]["error"] is None
    prefs = repo.get(principal, "search_preferences", "current")
    tenant = repo.get(principal, "tenants", "settings")
    assert prefs is not None and prefs.data["retention_days"] == 90
    assert tenant is not None and tenant.data["retention_days"] == 90

    # 2. Updating tenants/settings via REST syncs search_preferences.retention_days
    rest = client.put(
        f"/v1/tenant/settings?expected_version={tenant.version}",
        json={"owner_id": principal.user_id, "retention_days": 365},
    )
    assert rest.status_code == 200, rest.text
    prefs_after = repo.get(principal, "search_preferences", "current")
    tenant_after = repo.get(principal, "tenants", "settings")
    assert tenant_after is not None and tenant_after.data["retention_days"] == 365
    assert prefs_after is not None and prefs_after.data["retention_days"] == 365


def test_dashboard_high_fit_count_filters_by_current_profile_version(client, service):
    service.update_profile(
        {"display_name": "Test User", "consent_version": "v1", "locale": "pt-BR"}, 0
    )
    desc = "Senior Technical Program Manager leading cloud delivery."
    service.save(
        "jobs",
        "job-v1",
        {
            "title": "Senior TPM",
            "company": "Acme",
            "description": desc,
            "content_hash": hashlib.sha256(desc.encode()).hexdigest(),
            "source": "manual",
            "status": "active",
            "fit_score": 92.0,
            "assessment_profile_version": 1,
        },
    )

    query = {"query": "{ dashboardSummary { highFitJobsCount } }"}
    # Profile is at version 1 -> job-v1 counts
    res_v1 = client.post("/graphql", json=query).json()
    assert res_v1["data"]["dashboardSummary"]["highFitJobsCount"] == 1

    # Bump profile to version 2 -> stale v1 assessment must NOT count as high-fit
    service.update_profile(
        {"display_name": "Test User Updated", "consent_version": "v1", "locale": "pt-BR"}, 1
    )
    res_v2 = client.post("/graphql", json=query).json()
    assert res_v2["data"]["dashboardSummary"]["highFitJobsCount"] == 0


def test_retention_days_rejects_out_of_range_and_purge_is_noop_on_invalid(repo, service):
    from datetime import timedelta

    import pytest
    from career.models import Entity, now
    from career.retention import retention_step
    from career.service import DomainError

    service.update_profile(
        {"display_name": "Test User", "consent_version": "v1", "locale": "pt-BR"}, 0
    )
    for bad in (0, -1, 29, 1096, True, "90"):
        with pytest.raises(DomainError) as exc_pref:
            service.update_preferences({"retention_days": bad}, 0)
        assert exc_pref.value.code == "INVALID_RETENTION"

        with pytest.raises(DomainError) as exc_tenant:
            service.update_tenant_settings(
                {"owner_id": service.p.user_id, "retention_days": bad}, 1
            )
        assert exc_tenant.value.code == "INVALID_RETENTION"

    # Seed an old audit event and corrupt tenants/settings.retention_days directly in storage
    old_ts = now() - timedelta(days=400)
    repo.atomic(
        service.p,
        "audit_events",
        "old-audit-1",
        lambda _old: Entity(id="old-audit-1", created_at=old_ts, data={"action": "test"}),
        None,
    )
    repo.atomic(
        service.p,
        "tenants",
        "settings",
        lambda _old: Entity(
            id="settings", data={"owner_id": service.p.user_id, "retention_days": 0}
        ),
        None,
    )
    res = retention_step(service, "audit_events")
    assert res["deleted"] == 0
    assert res["examined"] == 0
    assert repo.get(service.p, "audit_events", "old-audit-1") is not None


def test_auto_draft_rejects_wrong_job_wrong_tenant_and_non_match_run(monkeypatch, repo, service):
    import career.app as api_module
    from career.app import create_app
    from career.auth import authenticate
    from career.config import Settings
    from career.models import Principal
    from career.service import Service
    from career.worker_auth import authenticate_worker, sign_scope
    from career.workflows import WorkflowControl
    from fastapi.testclient import TestClient

    monkeypatch.setenv("AV_KILL_SWITCH", "false")
    monkeypatch.setenv("AV_WORK_SIGNING_SECRET", "synthetic-capability-secret-for-tests-only")
    monkeypatch.setattr(api_module, "repository", lambda: repo)
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: service.p
    app.dependency_overrides[authenticate_worker] = lambda: None
    service.update_profile({"display_name": "Owner", "consent_version": "v1", "locale": "en"}, 0)
    desc = "Senior Technical Program Manager leading cloud delivery."
    service.save(
        "jobs",
        "job-a",
        {
            "title": "Job A",
            "company": "Acme",
            "description": desc,
            "content_hash": hashlib.sha256(desc.encode()).hexdigest(),
            "source": "manual",
            "status": "unknown",
        },
    )
    service.save(
        "jobs",
        "job-b",
        {
            "title": "Job B",
            "company": "Beta",
            "description": desc,
            "content_hash": hashlib.sha256(desc.encode()).hexdigest(),
            "source": "manual",
            "status": "unknown",
        },
    )

    with TestClient(app) as client:
        # (a) Lease for match on job-a MUST NOT trigger auto-draft for job-b
        match_run = service.enqueue("match", "match-job-a", job_id="job-a")
        claimed_match = WorkflowControl(service).claim(match_run.id)
        ticket_match = sign_scope(Settings(), service.p, match_run.id, "workflow")
        resp_wrong_job = client.post(
            "/internal/work/auto-draft/job-b",
            headers={
                "X-Work-Ticket": ticket_match,
                "X-Lease-Token": claimed_match.data["claim_token"],
            },
        )
        assert resp_wrong_job.status_code == 403

        # (b) Lease/ticket for another tenant MUST be rejected
        other_principal = Principal(user_id="other-user", tenant_id="other-tenant")
        other_service = Service(repo, other_principal, "corr-other", False)
        other_service.update_profile(
            {"display_name": "Other", "consent_version": "v1", "locale": "en"}, 0
        )
        ticket_other_tenant = sign_scope(Settings(), other_principal, match_run.id, "workflow")
        resp_wrong_tenant = client.post(
            "/internal/work/auto-draft/job-a",
            headers={
                "X-Work-Ticket": ticket_other_tenant,
                "X-Lease-Token": claimed_match.data["claim_token"],
            },
        )
        assert resp_wrong_tenant.status_code in (403, 404)

        # (c) Lease for a non-match run (search) MUST be rejected
        search_run = service.enqueue("search", "search-run-1")
        claimed_search = WorkflowControl(service).claim(search_run.id)
        ticket_search = sign_scope(Settings(), service.p, search_run.id, "workflow")
        resp_non_match = client.post(
            "/internal/work/auto-draft/job-a",
            headers={
                "X-Work-Ticket": ticket_search,
                "X-Lease-Token": claimed_search.data["claim_token"],
            },
        )
        assert resp_non_match.status_code == 403
