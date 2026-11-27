"""Tests for anti-hallucination, Fact QA blocking, bounded retries, and ATS optimization."""

from __future__ import annotations

import pytest
from agents_runtime.agents.nodes import ATSOptimizerAgent, FactQAAgent, _FactQALLMReview
from agents_runtime.checkpointer.memory import MemoryCheckpointer
from agents_runtime.graph.cv_tailoring_workflow import CVTailoringWorkflow
from agents_runtime.schemas.cv import (
    CVPatch,
    CVPatchItem,
    CVPatchOperation,
    FactQAVerdict,
)
from agents_runtime.schemas.evidence import ProfileEvidenceBase
from agents_runtime.schemas.jobs import JobIntelligence
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus
from conftest import ScriptedLLMProvider
from pydantic import ValidationError


def test_cv_patch_item_rejects_empty_evidence_ids() -> None:
    with pytest.raises(ValidationError):
        CVPatchItem(
            patch_id="p1",
            section="Experience",
            operation=CVPatchOperation.REPHRASE,
            proposed_text="Led cloud delivery.",
            evidence_ids=[],
            rationale="Align with JD",
        )


@pytest.mark.parametrize(
    ("patch_kwargs", "expected_claim_type"),
    [
        ({"claimed_companies": ["Google DeepMind"]}, "company"),
        ({"claimed_metrics": ["99% cost reduction ($50M saved)"]}, "metric"),
        ({"claimed_certifications": ["AWS Solutions Architect Professional"]}, "certification"),
        ({"claimed_dates": ["2015-01"]}, "date"),
        ({"evidence_ids": ["ev_nonexistent_999"]}, "evidence_missing"),
    ],
)
def test_fact_qa_blocks_fabricated_claims(
    sample_profile: ProfileEvidenceBase,
    patch_kwargs: dict,
    expected_claim_type: str,
) -> None:
    base_kwargs = {
        "patch_id": "p_bad",
        "section": "Experience",
        "operation": CVPatchOperation.REPHRASE,
        "proposed_text": "Adapted bullet with claimed fact.",
        "evidence_ids": ["ev_exp_1"],
        "rationale": "Tailoring",
    }
    base_kwargs.update(patch_kwargs)
    patch = CVPatch(
        patch_set_id="ps_1",
        tenant_id=sample_profile.tenant_id,
        job_id="job_tpm_01",
        base_cv_id="cv_en_2026",
        target_language="en",
        target_filename="CV_Candidate_2026_EN.pdf",
        items=[CVPatchItem(**base_kwargs)],
    )
    qa = FactQAAgent(provider=None)
    report, telemetry = qa.run(
        cv_patch=patch,
        profile=sample_profile,
        run_id="run_1",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_1",
        workflow_name="cv_tailoring",
    )
    assert telemetry is None
    assert report.verdict == FactQAVerdict.BLOCKED
    assert report.blocking_count >= 1
    assert any(f.claim_type == expected_claim_type for f in report.findings)


def test_cv_tailoring_workflow_retries_blocked_patch_and_passes_on_revision_2(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    architect_calls = {"count": 0}

    def handler(system_prompt, user_prompt, response_schema, context):
        if context.agent_name == "cv_architect":
            architect_calls["count"] += 1
            if architect_calls["count"] == 1:
                # Revision 1 fabricates a company and certification
                return CVPatch(
                    patch_set_id="ps_rev1",
                    tenant_id=sample_profile.tenant_id,
                    job_id=sample_job_intelligence.job_id,
                    base_cv_id="cv_en_2026",
                    target_language="en",
                    target_filename="CV_Candidate_2026_EN.pdf",
                    items=[
                        CVPatchItem(
                            patch_id="p1",
                            section="Experience",
                            operation=CVPatchOperation.REPHRASE,
                            proposed_text="TPM at Fabricated MegaCorp with CKA cert.",
                            evidence_ids=["ev_exp_1"],
                            rationale="Match JD",
                            claimed_companies=["Fabricated MegaCorp"],
                            claimed_certifications=["CKA"],
                        )
                    ],
                )
            # Revision 2 fixes the hallucinations using verified evidence only
            return CVPatch(
                patch_set_id="ps_rev2",
                tenant_id=sample_profile.tenant_id,
                job_id=sample_job_intelligence.job_id,
                base_cv_id="cv_en_2026",
                target_language="en",
                target_filename="CV_Candidate_2026_EN.pdf",
                items=[
                    CVPatchItem(
                        patch_id="p1",
                        section="Experience",
                        operation=CVPatchOperation.REPHRASE,
                        proposed_text=(
                            "Senior Technical Program Manager at Acme Cloud Corp: led 6 engineering "
                            "squads on GCP and Jira, achieving 35% reduction in release lead time."
                        ),
                        evidence_ids=["ev_exp_1"],
                        rationale="Highlight verified GCP & Jira program delivery",
                        claimed_companies=["Acme Cloud Corp"],
                        claimed_metrics=["35% reduction in release lead time"],
                        claimed_technologies=["GCP", "Jira"],
                    )
                ],
            )
        if context.agent_name == "fact_qa":
            return _FactQALLMReview(additional_findings=[], uncertain_items=[])
        raise AssertionError(f"Unexpected agent: {context.agent_name}")

    provider = ScriptedLLMProvider(handler)
    workflow = CVTailoringWorkflow(provider=provider, checkpointer=MemoryCheckpointer())
    initial = WorkflowState(
        run_id="run_cv_retry",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_cv_1",
        workflow_type="cv_tailoring",
        max_revisions=2,
        profile_evidence=sample_profile,
        target_job_intelligence=sample_job_intelligence,
    )
    final_state = workflow.invoke(initial)

    assert architect_calls["count"] == 2
    assert final_state.revision_count == 2
    assert final_state.fact_qa_report is not None
    assert final_state.fact_qa_report.verdict == FactQAVerdict.PASS
    assert final_state.status == WorkflowStatus.COMPLETED
    assert final_state.ready_for_document_renderer is True
    assert final_state.ats_report is not None
    # Kubernetes is not in candidate's evidence -> MUST be excluded from ATS recommendations
    assert "Kubernetes" in final_state.ats_report.unbacked_jd_keywords_excluded
    assert "GCP" in final_state.ats_report.matched_keywords


def test_cv_tailoring_blocks_forever_after_max_revisions_and_human_cannot_bypass_blocker(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    def handler(system_prompt, user_prompt, response_schema, context):
        if context.agent_name == "cv_architect":
            return CVPatch(
                patch_set_id="ps_bad",
                tenant_id=sample_profile.tenant_id,
                job_id=sample_job_intelligence.job_id,
                base_cv_id="cv_en_2026",
                target_language="en",
                target_filename="CV_Candidate_2026_EN.pdf",
                items=[
                    CVPatchItem(
                        patch_id="p_bad",
                        section="Experience",
                        operation=CVPatchOperation.REPHRASE,
                        proposed_text="Led NASA Mars mission.",
                        evidence_ids=["ev_exp_1"],
                        rationale="Bad",
                        claimed_companies=["NASA"],
                    )
                ],
            )
        return _FactQALLMReview()

    checkpointer = MemoryCheckpointer()
    workflow = CVTailoringWorkflow(
        provider=ScriptedLLMProvider(handler),
        checkpointer=checkpointer,
    )
    state = WorkflowState(
        run_id="run_cv_exhausted",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_cv_2",
        workflow_type="cv_tailoring",
        max_revisions=2,
        profile_evidence=sample_profile,
        target_job_intelligence=sample_job_intelligence,
    )
    paused = workflow.invoke(state)
    assert paused.revision_count == 2
    assert paused.status == WorkflowStatus.AWAITING_HUMAN
    assert paused.ready_for_document_renderer is False
    assert paused.fact_qa_report is not None
    assert paused.fact_qa_report.verdict == FactQAVerdict.BLOCKED

    # Non-bypassable Fact QA gate: even approved=True must NOT render a BLOCKED patch
    resumed = workflow.resume_human_review(
        tenant_id=sample_profile.tenant_id,
        run_id="run_cv_exhausted",
        approved=True,
    )
    assert resumed.status == WorkflowStatus.FAILED
    assert resumed.ready_for_document_renderer is False


def test_ats_optimizer_never_guarantees_passage(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    patch = CVPatch(
        patch_set_id="ps_ats",
        tenant_id=sample_profile.tenant_id,
        job_id=sample_job_intelligence.job_id,
        base_cv_id="cv_en_2026",
        target_language="en",
        target_filename="CV_Candidate_2026_EN.pdf",
        items=[
            CVPatchItem(
                patch_id="p1",
                section="Experience",
                operation=CVPatchOperation.EMPHASIZE,
                proposed_text="Managed GCP, Jira, and Python automation.",
                evidence_ids=["ev_exp_1"],
                rationale="Evidence-backed keywords",
            )
        ],
    )
    report = ATSOptimizerAgent().run(
        job_intel=sample_job_intelligence,
        profile=sample_profile,
        cv_patch=patch,
    )
    assert "does not guarantee" in report.disclaimer.lower()
    assert "Kubernetes" in report.unbacked_jd_keywords_excluded
    assert set(report.matched_keywords) == {"GCP", "Jira", "Python"}


def test_deterministic_fact_qa_cannot_be_overridden_by_permissive_llm(
    sample_profile: ProfileEvidenceBase,
) -> None:
    """Even if LLM Fact QA returns PASS (zero findings), deterministic blockers MUST block."""
    from agents_runtime.agents.nodes import FactQAAgent, _FactQALLMReview

    def permissive_llm(_sys, _usr, _schema, _ctx):
        return _FactQALLMReview(additional_findings=[], uncertain_items=[])

    agent = FactQAAgent(ScriptedLLMProvider(permissive_llm))
    fabricated_patch = CVPatch(
        patch_set_id="ps_llm_bypass_attempt",
        tenant_id=sample_profile.tenant_id,
        job_id="job_tpm_01",
        base_cv_id="cv_en_2026",
        target_language="en",
        target_filename="CV_Candidate_2026_EN.pdf",
        items=[
            CVPatchItem(
                patch_id="p_bad",
                section="Experience",
                operation=CVPatchOperation.REPHRASE,
                proposed_text="Led $90M AI program at FakeCorp with AWS Pro certification.",
                evidence_ids=["ev_exp_1"],
                rationale="Hallucinated claim",
                claimed_companies=["FakeCorp"],
                claimed_metrics=["$90M"],
                claimed_certifications=["AWS Pro"],
            )
        ],
    )
    report, telemetry = agent.run(
        cv_patch=fabricated_patch,
        profile=sample_profile,
        run_id="run_det_auth",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_det_auth",
        workflow_name="cv_tailoring",
    )
    assert telemetry is not None
    assert report.verdict == FactQAVerdict.BLOCKED
    assert report.blocking_count >= 3
