"""Unit tests for Greenhouse, Lever, Remotive, and ManualImport adapters."""

from __future__ import annotations

import httpx
import pytest
from discovery.adapters import (
    AdapterFetchError,
    GreenhouseAdapter,
    GreenhouseConfig,
    LeverAdapter,
    LeverConfig,
    ManualImportAdapter,
    ManualJobInput,
    RemotiveAdapter,
    RemotiveConfig,
)
from discovery.models import WorkMode
from discovery.rate_limit import RateLimiter
from discovery.security import SSRFGuard


def _mock_guard() -> SSRFGuard:
    return SSRFGuard(dns_resolver=lambda host, port: ["104.18.32.7"])


async def test_greenhouse_adapter_normalizes_and_preserves_missing_salary() -> None:
    payload = {
        "jobs": [
            {
                "id": 8940982002,
                "title": "Senior Technical Program Manager",
                "company_name": "Acme Cloud",
                "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/8940982002?gh_src=abc",
                "location": {"name": "Remote, Brazil"},
                "first_published": "2026-11-20T12:00:00Z",
                "language": "en",
                "departments": [{"id": 1, "name": "Engineering Program Management"}],
                "content": "&lt;p&gt;Lead cross-functional AI delivery programs.&lt;/p&gt;",
            },
            {
                "id": 8940982003,
                "title": "Delivery Manager",
                "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/8940982003",
                "location": {"name": "Niterói, RJ (Hybrid)"},
                "content": "<p>Manage enterprise delivery squads.</p>",
            },
        ]
    }

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        adapter = GreenhouseAdapter(
            GreenhouseConfig(board_token="acme", company_display_name="Acme Corp"),  # noqa: S106 - public ATS board identifier, not a password.
            ssrf_guard=_mock_guard(),
            rate_limiter=RateLimiter(requests_per_second=100.0),
            client=client,
        )
        jobs, tel = await adapter.fetch_and_normalize()

    assert tel.fetched_count == 2
    assert tel.normalized_count == 2
    assert tel.error_count == 0
    assert tel.http_status == 200

    first, second = jobs
    assert first.source_id == "greenhouse:acme"
    assert first.company == "Acme Cloud"
    assert first.work_mode == WorkMode.REMOTE
    assert first.compensation is None
    assert first.missing_compensation is True
    assert first.posted_at is not None
    assert first.canonical_url == "https://job-boards.greenhouse.io/acme/jobs/8940982002"
    assert "Lead cross-functional AI delivery programs." in first.description_text

    assert second.company == "Acme Corp"
    assert second.work_mode == WorkMode.HYBRID
    assert second.posted_at is None  # Never invented when absent
    assert second.compensation is None
    assert second.missing_compensation is True


async def test_lever_adapter_normalizes_structured_fields() -> None:
    payload = [
        {
            "id": "2a55d6c9-c564-443a-be3e-a3851db5a93b",
            "text": "AI Project Manager",
            "hostedUrl": "https://jobs.lever.co/exampleco/2a55d6c9-c564-443a-be3e-a3851db5a93b?utm_source=board",
            "applyUrl": "https://jobs.lever.co/exampleco/2a55d6c9-c564-443a-be3e-a3851db5a93b/apply",
            "createdAt": 1763596800000,
            "workplaceType": "remote",
            "categories": {
                "commitment": "Full-time",
                "department": "AI Platform",
                "team": "Delivery",
                "location": "Brazil - Remote",
            },
            "descriptionPlain": "Own AI delivery roadmap across engineering teams.",
            "lists": [{"text": "Requirements", "content": "<li>8+ years IT PM</li>"}],
            "additionalPlain": "Equal opportunity employer.",
        }
    ]

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        adapter = LeverAdapter(
            LeverConfig(company_slug="exampleco", company_display_name="ExampleCo"),
            ssrf_guard=_mock_guard(),
            rate_limiter=RateLimiter(requests_per_second=100.0),
            client=client,
        )
        jobs, tel = await adapter.fetch_and_normalize()

    assert tel.normalized_count == 1
    job = jobs[0]
    assert job.source_id == "lever:exampleco"
    assert job.company == "ExampleCo"
    assert job.work_mode == WorkMode.REMOTE
    assert job.posted_at is not None
    assert job.compensation is None
    assert job.missing_compensation is True
    assert "Requirements: 8+ years IT PM" in job.description_text
    assert (
        job.canonical_url == "https://jobs.lever.co/exampleco/2a55d6c9-c564-443a-be3e-a3851db5a93b"
    )


async def test_remotive_adapter_preserves_attribution_and_salary_semantics() -> None:
    payload = {
        "0-legal-notice": "Link back and attribute Remotive.",
        "jobs": [
            {
                "id": 2091177,
                "url": "https://remotive.com/remote-jobs/project-management/tpm-2091177",
                "title": "Technical Program Manager",
                "company_name": "GlobalTech",
                "category": "Project Management",
                "job_type": "full_time",
                "publication_date": "2026-11-19T14:58:42",
                "candidate_required_location": "LATAM",
                "salary": "$120,000 - $140,000",
                "tags": ["agile", "pmo"],
                "description": "<p>Lead global engineering programs.</p>",
            },
            {
                "id": 2091178,
                "url": "https://remotive.com/remote-jobs/project-management/pmo-2091178",
                "title": "PMO Lead",
                "company_name": "GlobalTech",
                "category": "Project Management",
                "publication_date": "",
                "candidate_required_location": "Worldwide",
                "salary": "",
                "description": "<p>Build PMO governance.</p>",
            },
        ],
    }

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as client:
        adapter = RemotiveAdapter(
            RemotiveConfig(limit=10),
            ssrf_guard=_mock_guard(),
            rate_limiter=RateLimiter(requests_per_second=100.0),
            client=client,
        )
        jobs, tel = await adapter.fetch_and_normalize()

    assert tel.normalized_count == 2
    with_sal, without_sal = jobs
    assert with_sal.source_attribution == "Remotive"
    assert with_sal.url == "https://remotive.com/remote-jobs/project-management/tpm-2091177"
    assert with_sal.compensation is not None
    assert with_sal.compensation.raw_text == "$120,000 - $140,000"
    assert with_sal.missing_compensation is False

    assert without_sal.compensation is None
    assert without_sal.missing_compensation is True
    assert without_sal.posted_at is None


async def test_manual_import_adapter_normalizes_without_network() -> None:
    adapter = ManualImportAdapter(
        items=[
            ManualJobInput(
                title="Gerente de Projetos de TI Sênior",
                company="Banco Exemplo",
                location="Niterói, RJ - Híbrido",
                description="Liderar entregas de transformação digital e IA.",
            )
        ]
    )
    jobs, tel = await adapter.fetch_and_normalize()
    assert tel.normalized_count == 1
    assert jobs[0].source_id == "manual_import"
    assert jobs[0].work_mode == WorkMode.HYBRID
    assert jobs[0].url.startswith("manual://import/")
    assert jobs[0].compensation is None
    assert jobs[0].missing_compensation is True


async def test_adapter_surfaces_provider_500_failure_and_handles_429_retry() -> None:
    calls = {"count": 0}

    def retry_handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.1"})
        return httpx.Response(200, json={"jobs": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(retry_handler)) as client:
        adapter = GreenhouseAdapter(
            GreenhouseConfig(board_token="acme", max_retries=2),  # noqa: S106 - public ATS board identifier, not a password.
            ssrf_guard=_mock_guard(),
            rate_limiter=RateLimiter(requests_per_second=100.0),
            client=client,
        )
        jobs, tel = await adapter.fetch_and_normalize()
        assert jobs == []
        assert tel.rate_limited_count == 1
        assert calls["count"] == 2

    fail_transport = httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable"))
    async with httpx.AsyncClient(transport=fail_transport) as client:
        failing = GreenhouseAdapter(
            GreenhouseConfig(board_token="acme", max_retries=0),  # noqa: S106 - public ATS board identifier, not a password.
            ssrf_guard=_mock_guard(),
            rate_limiter=RateLimiter(requests_per_second=100.0),
            client=client,
        )
        with pytest.raises(AdapterFetchError) as exc_info:
            await failing.fetch_and_normalize()
        assert exc_info.value.http_status == 503
