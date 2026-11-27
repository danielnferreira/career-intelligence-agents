"""Shared fixtures and deterministic mock LLMProvider for agents_runtime tests."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import pytest
from agents_runtime.providers.base import (
    LLMInvocationContext,
    LLMProvider,
    LLMResult,
)
from agents_runtime.schemas.evidence import (
    EvidenceCategory,
    EvidenceItem,
    ProfileEvidenceBase,
)
from agents_runtime.schemas.jobs import JobIntelligence
from agents_runtime.schemas.workflow import UsageTelemetry
from pydantic import BaseModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class ScriptedLLMProvider(LLMProvider):
    """Deterministic test provider returning scripted Pydantic responses per agent."""

    def __init__(
        self,
        handler: Callable[[str, str, type[BaseModel], LLMInvocationContext], BaseModel],
    ) -> None:
        self.handler = handler
        self.calls: list[LLMInvocationContext] = []

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
        context: LLMInvocationContext,
        temperature: float = 0.0,
    ) -> LLMResult[SchemaT]:
        self.calls.append(context)
        raw = self.handler(system_prompt, user_prompt, response_schema, context)
        parsed = response_schema.model_validate(raw.model_dump())
        telemetry = UsageTelemetry(
            run_id=context.run_id,
            tenant_id=context.tenant_id,
            correlation_id=context.correlation_id,
            workflow_name=context.workflow_name,
            agent_name=context.agent_name,
            model_name="gemini-2.5-pro" if context.tier.value == "pro" else "gemini-2.5-flash",
            prompt_tokens=120,
            completion_tokens=80,
            total_tokens=200,
            latency_ms=42.5,
            estimated_cost_usd=0.0005,
            kill_switch_active=False,
            success=True,
        )
        return LLMResult(parsed=parsed, telemetry=telemetry)


@pytest.fixture
def sample_profile() -> ProfileEvidenceBase:
    return ProfileEvidenceBase(
        tenant_id="tenant_demo",
        candidate_id="cand_001",
        candidate_name="Synthetic Candidate",
        base_cv_pt_id="cv_pt_2026",
        base_cv_en_id="cv_en_2026",
        items=[
            EvidenceItem(
                evidence_id="ev_exp_1",
                category=EvidenceCategory.EXPERIENCE,
                document_id="cv_en_2026",
                language="en",
                page=1,
                section="Experience",
                excerpt=(
                    "Senior Technical Program Manager at Acme Cloud Corp (2022-01 to 2026-01). "
                    "Led cross-functional delivery across 6 engineering squads, reducing release "
                    "lead time by 35% using Jira, GCP, and Python automation."
                ),
                company="Acme Cloud Corp",
                role="Senior Technical Program Manager",
                start_date="2022-01",
                end_date="2026-01",
                metrics=["35% reduction in release lead time", "6 engineering squads"],
                technologies=["Jira", "GCP", "Python", "SQL"],
            ),
            EvidenceItem(
                evidence_id="ev_cert_1",
                category=EvidenceCategory.CERTIFICATION,
                document_id="cv_en_2026",
                language="en",
                page=2,
                section="Certifications",
                excerpt="PMP - Project Management Professional (PMI).",
                certifications=["PMP"],
            ),
        ],
    )


@pytest.fixture
def sample_job_intelligence() -> JobIntelligence:
    return JobIntelligence(
        job_id="job_tpm_01",
        role_normalized="Senior Technical Program Manager",
        seniority="senior",
        language="en",
        required_skills=["Technical Program Management", "GCP", "Jira", "Stakeholder Management"],
        preferred_skills=["Python", "Kubernetes"],
        responsibilities=["Lead cross-functional engineering programs", "Manage delivery metrics"],
        domain_keywords=["SaaS", "Cloud"],
        compensation_mentioned=False,
        evidence_quotes=["Lead cross-functional engineering programs on GCP"],
    )
