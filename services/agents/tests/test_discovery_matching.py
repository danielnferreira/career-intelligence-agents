"""Tests for Discovery & Matching LangGraph workflow, explainable scoring, and Market Intelligence."""

from __future__ import annotations

import pytest
from agents_runtime.agents.deterministic import compute_weighted_match_report
from agents_runtime.agents.nodes import _MatchingAssessmentBundle
from agents_runtime.checkpointer.memory import MemoryCheckpointer
from agents_runtime.graph.discovery_workflow import DiscoveryMatchingWorkflow
from agents_runtime.providers.base import ModelTier
from agents_runtime.schemas.evidence import ProfileEvidenceBase
from agents_runtime.schemas.jobs import (
    JobIntelligence,
    JobPosting,
    VerificationStatus,
    WorkMode,
)
from agents_runtime.schemas.matching import RequirementAssessment, RequirementStatus
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus
from conftest import ScriptedLLMProvider


class _MockAdapter:
    source_id = "greenhouse"

    def __init__(self, jobs: list[JobPosting]) -> None:
        self._jobs = jobs

    def fetch_jobs(self, query=None) -> list[JobPosting]:
        return list(self._jobs)


def test_weighted_match_score_keeps_fit_score_and_confidence_separate() -> None:
    assessments = [
        RequirementAssessment(
            requirement="GCP",
            weight=2.0,
            status=RequirementStatus.MET,
            score=1.0,
            evidence_ids=["ev_exp_1"],
            rationale="Verified GCP program delivery.",
        ),
        RequirementAssessment(
            requirement="Terraform",
            weight=1.0,
            status=RequirementStatus.UNKNOWN,
            score=0.5,
            evidence_ids=[],
            rationale="Not explicitly mentioned in base CV.",
        ),
    ]
    report = compute_weighted_match_report(
        job_id="job_1",
        tenant_id="tenant_daniel",
        assessments=assessments,
        min_fit_threshold=80.0,
    )
    # Weighted fit: (2.0*1.0 + 1.0*0.5) / 3.0 * 100 = 83.33
    assert report.fit_score == pytest.approx(83.33, abs=0.05)
    assert report.meets_threshold is True
    # Confidence is strictly separate (0-1.0) and penalized by UNKNOWN requirement
    assert 0.0 < report.confidence < 0.85


def test_discovery_matching_workflow_end_to_end(sample_profile: ProfileEvidenceBase) -> None:
    jobs = [
        JobPosting(
            job_id="job_tpm_active",
            external_id="gh_101",
            source_id="greenhouse",
            title="Senior Technical Program Manager",
            company="CloudScale",
            location="Remote - Brazil",
            country="BR",
            work_mode=WorkMode.REMOTE,
            url="https://boards.greenhouse.io/cloudscale/jobs/101?utm_source=email&gh_src=xyz",
            description_text="Lead GCP and Python engineering delivery programs with Jira.",
            salary_min=20000.0,
            salary_max=28000.0,
            salary_currency="BRL",
        ),
        # Duplicate via tracking param variation
        JobPosting(
            job_id="job_tpm_dup",
            external_id="gh_101_dup",
            source_id="greenhouse",
            title="Senior Technical Program Manager",
            company="CloudScale",
            location="Remote - Brazil",
            country="BR",
            work_mode=WorkMode.REMOTE,
            url="https://boards.greenhouse.io/cloudscale/jobs/101?ref=partner",
            description_text="Lead GCP and Python engineering delivery programs with Jira.",
        ),
        # Low-fit active job (below 80% threshold)
        JobPosting(
            job_id="job_rust_lowfit",
            external_id="gh_202",
            source_id="greenhouse",
            title="Embedded Rust Kernel Engineer",
            company="SiliconCo",
            location="São Paulo",
            country="BR",
            work_mode=WorkMode.ONSITE,
            url="https://boards.greenhouse.io/siliconco/jobs/202",
            description_text="Write low-level Rust and C firmware for custom ASICs.",
        ),
        # Closed job (even on HTTP 200 content)
        JobPosting(
            job_id="job_closed_pt",
            external_id="gh_303",
            source_id="greenhouse",
            title="Delivery Manager",
            company="OldCorp",
            location="Remote - Brazil",
            country="BR",
            work_mode=WorkMode.REMOTE,
            url="https://boards.greenhouse.io/oldcorp/jobs/303",
            description_text="Atenção: esta vaga encerrada não aceita mais candidaturas.",
        ),
    ]

    def handler(system_prompt, user_prompt, response_schema, context):
        if context.agent_name == "job_intelligence":
            if "CloudScale" in user_prompt:
                return JobIntelligence(
                    job_id="job_tpm_active",
                    role_normalized="Senior Technical Program Manager",
                    seniority="senior",
                    language="en",
                    required_skills=["GCP", "Jira", "Program Management"],
                    preferred_skills=["Python"],
                    compensation_mentioned=True,
                    salary_min=20000.0,
                    salary_max=28000.0,
                    salary_currency="BRL",
                )
            return JobIntelligence(
                job_id="job_rust_lowfit",
                role_normalized="Embedded Rust Kernel Engineer",
                seniority="senior",
                language="en",
                required_skills=["Rust", "C", "ASIC Firmware"],
                compensation_mentioned=False,
            )

        # matching_gap
        if '"job_id": "job_tpm_active"' in user_prompt or "job_tpm_active" in user_prompt:
            return _MatchingAssessmentBundle(
                assessments=[
                    RequirementAssessment(
                        requirement="GCP",
                        weight=2.0,
                        status=RequirementStatus.MET,
                        score=1.0,
                        evidence_ids=["ev_exp_1"],
                        rationale="Verified GCP program delivery at Acme Cloud Corp.",
                    ),
                    RequirementAssessment(
                        requirement="Jira",
                        weight=1.0,
                        status=RequirementStatus.MET,
                        score=1.0,
                        evidence_ids=["ev_exp_1"],
                        rationale="Verified Jira usage.",
                    ),
                ],
            )
        return _MatchingAssessmentBundle(
            assessments=[
                RequirementAssessment(
                    requirement="Rust",
                    weight=2.0,
                    status=RequirementStatus.UNMET,
                    score=0.0,
                    evidence_ids=[],
                    rationale="No Rust experience in evidence base.",
                ),
                RequirementAssessment(
                    requirement="ASIC Firmware",
                    weight=2.0,
                    status=RequirementStatus.UNMET,
                    score=0.0,
                    evidence_ids=[],
                    rationale="No ASIC firmware experience.",
                ),
            ],
        )

    provider = ScriptedLLMProvider(handler)
    checkpointer = MemoryCheckpointer()
    workflow = DiscoveryMatchingWorkflow(
        provider=provider,
        adapters=[_MockAdapter(jobs)],
        checkpointer=checkpointer,
    )

    initial = WorkflowState(
        run_id="run_disc_1",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_disc_1",
        workflow_type="discovery_matching",
        min_fit_threshold=80.0,
        profile_evidence=sample_profile,
    )
    final = workflow.invoke(initial)

    assert final.status == WorkflowStatus.COMPLETED
    # 4 postings -> 1 duplicate + 1 closed -> only 2 active unique jobs analyzed
    closed = [v for v in final.verified_jobs if v.posting.job_id == "job_closed_pt"][0]
    dup = [v for v in final.verified_jobs if v.posting.job_id == "job_tpm_dup"][0]
    assert closed.verification_status == VerificationStatus.CLOSED
    assert dup.is_duplicate is True
    assert dup.duplicate_of == "job_tpm_active"

    assert set(final.job_intelligence.keys()) == {"job_tpm_active", "job_rust_lowfit"}
    assert set(final.match_reports.keys()) == {"job_tpm_active", "job_rust_lowfit"}

    # Only >= 80% job is shortlisted
    assert final.shortlisted_job_ids == ["job_tpm_active"]
    assert final.match_reports["job_tpm_active"].fit_score >= 80.0
    assert "not an ATS approval guarantee" in final.match_reports["job_tpm_active"].disclaimer

    # Market intelligence report populated
    mi = final.market_intelligence
    assert mi is not None
    assert mi.sample_size == 3  # non-duplicate postings
    assert mi.active_jobs_count == 2
    assert mi.above_threshold_count == 1
    assert mi.sources == ["greenhouse"]
    assert len(mi.limitations) > 0

    # All discovery LLM calls used FLASH tier
    assert all(c.tier == ModelTier.FLASH for c in provider.calls)
