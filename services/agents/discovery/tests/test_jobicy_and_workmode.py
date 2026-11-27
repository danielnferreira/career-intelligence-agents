"""Unit tests for JobicyAdapter and PT/EN work_mode inference."""

from __future__ import annotations

import asyncio

import httpx
from discovery.adapters import (
    GreenhouseAdapter,
    GreenhouseConfig,
    JobicyAdapter,
    JobicyConfig,
    infer_work_mode,
)
from discovery.models import WorkMode
from discovery.security import SSRFGuard


def test_infer_work_mode_portuguese_and_english_variants():
    assert infer_work_mode("São Paulo - Modelo Híbrido") == WorkMode.HYBRID
    assert infer_work_mode("Rio de Janeiro (semi-presencial)") == WorkMode.HYBRID
    assert infer_work_mode("Vaga 100% presencial no escritório") == WorkMode.ONSITE
    assert infer_work_mode("On-site in-office role") == WorkMode.ONSITE
    assert infer_work_mode("100% remoto / teletrabalho") == WorkMode.REMOTE
    assert infer_work_mode("Trabalho remoto - home office") == WorkMode.REMOTE
    assert infer_work_mode("Worldwide") == WorkMode.REMOTE


def test_greenhouse_infers_work_mode_from_pt_description_when_location_is_city_only():
    adapter = GreenhouseAdapter(GreenhouseConfig(board_token="stone"))  # noqa: S106
    posting = adapter.normalize(
        {
            "id": 42,
            "title": "Gerente de Projetos de TI",
            "location": {"name": "Rio de Janeiro, RJ"},
            "absolute_url": "https://boards.greenhouse.io/stone/jobs/42",
            "content": "<p>Atuação em modelo híbrido 2x por semana no escritório do RJ.</p>",
        }
    )
    assert posting.work_mode == WorkMode.HYBRID


def test_jobicy_adapter_fetches_and_normalizes_brazil_remote_jobs():
    payload = {
        "jobs": [
            {
                "id": 99101,
                "url": "https://jobicy.com/jobs/99101-senior-tpm",
                "jobTitle": "Senior Technical Program Manager",
                "companyName": "CloudBR",
                "jobGeo": "Brazil",
                "jobDescription": "<p>Lead cloud and AI delivery programs from Brazil.</p>",
                "jobIndustry": ["Engineering"],
                "pubDate": "2026-11-25T10:00:00Z",
                "annualSalaryMin": 90000,
                "annualSalaryMax": 120000,
                "salaryCurrency": "USD",
            }
        ]
    }

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "jobicy.com"
        assert request.url.params.get("geo") == "brazil"
        assert request.url.params.get("count") == "50"
        return httpx.Response(
            200,
            json=payload,
            headers={"content-type": "application/json"},
        )

    transport = httpx.MockTransport(_handler)

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            guard = SSRFGuard(
                allowed_hosts=frozenset({"jobicy.com"}),
                dns_resolver=lambda _host, _port: ["93.184.216.34"],
            )
            adapter = JobicyAdapter(
                JobicyConfig(geo="brazil", count=50),
                ssrf_guard=guard,
                client=client,
            )
            postings, telemetry = await adapter.fetch_and_normalize()
            assert telemetry.http_status == 200
            assert len(postings) == 1
            job = postings[0]
            assert job.source_id == "jobicy:brazil"
            assert job.work_mode == WorkMode.REMOTE
            assert job.location == "Brazil"
            assert job.compensation is not None
            assert job.compensation.min_amount == 90000.0
            assert job.compensation.currency == "USD"

    asyncio.run(_run())
