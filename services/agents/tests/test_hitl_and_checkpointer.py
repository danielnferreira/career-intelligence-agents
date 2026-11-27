"""Tests for Human-in-the-Loop checkpoint pause/resume, cancellation, Firestore, and tenancy."""

from __future__ import annotations

from typing import Any

import pytest
from agents_runtime.agents.nodes import _FactQALLMReview
from agents_runtime.checkpointer.base import RunNotFoundError, TenantIsolationError
from agents_runtime.checkpointer.firestore import FirestoreCheckpointer
from agents_runtime.checkpointer.memory import MemoryCheckpointer
from agents_runtime.graph.cv_tailoring_workflow import CVTailoringWorkflow
from agents_runtime.schemas.cv import (
    CVPatch,
    CVPatchItem,
    CVPatchOperation,
    FactQAFinding,
    FactQAVerdict,
)
from agents_runtime.schemas.evidence import ProfileEvidenceBase
from agents_runtime.schemas.jobs import JobIntelligence
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus
from conftest import ScriptedLLMProvider


class _FakeFirestoreSnap:
    def __init__(self, doc_id: str, data: dict[str, Any] | None) -> None:
        self.id = doc_id
        self._data = data
        self.exists = data is not None

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data or {})


class _FakeFirestoreDocRef:
    def __init__(self, store: dict[str, dict[str, Any]], path: str) -> None:
        self._store = store
        self._path = path
        self.id = path.rsplit("/", 1)[-1]

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        if merge and self._path in self._store:
            self._store[self._path].update(data)
        else:
            self._store[self._path] = dict(data)

    def get(self) -> _FakeFirestoreSnap:
        return _FakeFirestoreSnap(self.id, self._store.get(self._path))

    def collection(self, name: str) -> _FakeFirestoreCollection:
        return _FakeFirestoreCollection(self._store, f"{self._path}/{name}")


class _FakeFirestoreCollection:
    def __init__(self, store: dict[str, dict[str, Any]], prefix: str) -> None:
        self._store = store
        self._prefix = prefix

    def document(self, doc_id: str) -> _FakeFirestoreDocRef:
        return _FakeFirestoreDocRef(self._store, f"{self._prefix}/{doc_id}")

    def stream(self) -> list[_FakeFirestoreSnap]:
        prefix_slash = f"{self._prefix}/"
        snaps: list[_FakeFirestoreSnap] = []
        for path, data in self._store.items():
            if path.startswith(prefix_slash):
                rest = path[len(prefix_slash) :]
                if "/" not in rest:
                    snaps.append(_FakeFirestoreSnap(rest, data))
        return snaps


class _FakeFirestoreClient:
    def __init__(self) -> None:
        self.store: dict[str, dict[str, Any]] = {}

    def collection(self, name: str) -> _FakeFirestoreCollection:
        return _FakeFirestoreCollection(self.store, name)


def _uncertain_provider(
    profile: ProfileEvidenceBase, job_intel: JobIntelligence
) -> ScriptedLLMProvider:
    def handler(system_prompt, user_prompt, response_schema, context):
        if context.agent_name == "cv_architect":
            return CVPatch(
                patch_set_id="ps_hitl",
                tenant_id=profile.tenant_id,
                job_id=job_intel.job_id,
                base_cv_id="cv_en_2026",
                target_language="en",
                target_filename="CV_Candidate_2026_EN.pdf",
                items=[
                    CVPatchItem(
                        patch_id="p1",
                        section="Experience",
                        operation=CVPatchOperation.REPHRASE,
                        proposed_text="Directed 6 cross-functional squads on GCP at Acme Cloud Corp.",
                        evidence_ids=["ev_exp_1"],
                        rationale="Align leadership verb",
                        claimed_companies=["Acme Cloud Corp"],
                        claimed_technologies=["GCP"],
                    )
                ],
            )
        return _FactQALLMReview(
            additional_findings=[
                FactQAFinding(
                    patch_id="p1",
                    severity="warning",
                    claim_type="uncertain_alignment",
                    claimed_value="Directed",
                    reason="Original excerpt says 'Led'; confirm 'Directed' is accurate.",
                    referenced_evidence_ids=["ev_exp_1"],
                )
            ],
            uncertain_items=["p1"],
        )

    return ScriptedLLMProvider(handler)


def test_hitl_pause_resume_approve_and_reject(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    checkpointer = MemoryCheckpointer()
    workflow = CVTailoringWorkflow(
        provider=_uncertain_provider(sample_profile, sample_job_intelligence),
        checkpointer=checkpointer,
    )
    initial = WorkflowState(
        run_id="run_hitl_approve",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_hitl_1",
        workflow_type="cv_tailoring",
        profile_evidence=sample_profile,
        target_job_intelligence=sample_job_intelligence,
    )
    paused = workflow.invoke(initial)
    assert paused.status == WorkflowStatus.AWAITING_HUMAN
    assert paused.awaiting_human_review is True
    assert paused.ready_for_document_renderer is False
    assert paused.fact_qa_report is not None
    assert paused.fact_qa_report.verdict == FactQAVerdict.NEEDS_HUMAN_REVIEW

    # Approve via human review -> ready for document renderer
    resumed = workflow.resume_human_review(
        tenant_id=sample_profile.tenant_id,
        run_id="run_hitl_approve",
        approved=True,
        feedback="Confirmed 'Directed' matches scope.",
    )
    assert resumed.status == WorkflowStatus.COMPLETED
    assert resumed.ready_for_document_renderer is True
    assert resumed.human_approved is True

    # Reject path -> cancelled cleanly
    initial_rej = initial.model_copy(update={"run_id": "run_hitl_reject"})
    paused_rej = workflow.invoke(initial_rej)
    assert paused_rej.status == WorkflowStatus.AWAITING_HUMAN
    rejected = workflow.resume_human_review(
        tenant_id=sample_profile.tenant_id,
        run_id="run_hitl_reject",
        approved=False,
        feedback="Keep original wording.",
    )
    assert rejected.status == WorkflowStatus.CANCELLED
    assert rejected.ready_for_document_renderer is False


def test_cancellation_stops_workflow_cleanly(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    checkpointer = MemoryCheckpointer()
    provider = _uncertain_provider(sample_profile, sample_job_intelligence)
    workflow = CVTailoringWorkflow(provider=provider, checkpointer=checkpointer)

    initial = WorkflowState(
        run_id="run_cancel_1",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_cancel",
        workflow_type="cv_tailoring",
        profile_evidence=sample_profile,
        target_job_intelligence=sample_job_intelligence,
    )
    checkpointer.save(node_name="init", state=initial)
    checkpointer.mark_cancelled(tenant_id=sample_profile.tenant_id, run_id="run_cancel_1")

    final = workflow.invoke(initial)
    assert final.status == WorkflowStatus.CANCELLED
    assert final.cancelled is True
    assert len(provider.calls) == 0


def test_multi_tenant_isolation_on_memory_and_firestore_checkpointers(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    state_a = WorkflowState(
        run_id="run_shared_id_1",
        tenant_id="tenant_a",
        correlation_id="corr_a",
        workflow_type="cv_tailoring",
    )

    # 1. MemoryCheckpointer enforces strict owner check raising TenantIsolationError
    mem_cp = MemoryCheckpointer()
    mem_cp.save(node_name="supervisor", state=state_a)
    loaded = mem_cp.load_latest(tenant_id="tenant_a", run_id="run_shared_id_1")
    assert loaded is not None and loaded.tenant_id == "tenant_a"
    with pytest.raises(TenantIsolationError):
        mem_cp.load_latest(tenant_id="tenant_b", run_id="run_shared_id_1")
    with pytest.raises(TenantIsolationError):
        mem_cp.list_checkpoints(tenant_id="tenant_b", run_id="run_shared_id_1")
    with pytest.raises(TenantIsolationError):
        mem_cp.mark_cancelled(tenant_id="tenant_b", run_id="run_shared_id_1")

    # 2. FirestoreCheckpointer physically partitions under tenants/{tenant_id}/workflow_runs/{run_id}
    fake_db = _FakeFirestoreClient()
    fs_cp = FirestoreCheckpointer(client=fake_db)
    fs_cp.save(node_name="supervisor", state=state_a)
    fs_loaded = fs_cp.load_latest(tenant_id="tenant_a", run_id="run_shared_id_1")
    assert fs_loaded is not None and fs_loaded.tenant_id == "tenant_a"

    # Tenant B sees zero data from Tenant A and cannot cancel a non-existent run
    assert fs_cp.load_latest(tenant_id="tenant_b", run_id="run_shared_id_1") is None
    assert fs_cp.list_checkpoints(tenant_id="tenant_b", run_id="run_shared_id_1") == []
    with pytest.raises(RunNotFoundError):
        fs_cp.mark_cancelled(tenant_id="tenant_b", run_id="run_shared_id_1")
    assert fs_cp.is_cancelled(tenant_id="tenant_a", run_id="run_shared_id_1") is False

    # Verify Firestore stored strictly under tenant-scoped hierarchy
    assert any(
        k.startswith("tenants/tenant_a/workflow_runs/run_shared_id_1/checkpoints/")
        for k in fake_db.store
    )

    # Mismatched OR missing tenant_id inside a stored doc fails closed with TenantIsolationError
    fake_db.store["tenants/tenant_b/workflow_runs/corrupt_run"] = {
        "run_id": "corrupt_run",
        "tenant_id": "tenant_a",
    }
    with pytest.raises(TenantIsolationError):
        fs_cp.load_latest(tenant_id="tenant_b", run_id="corrupt_run")

    fake_db.store["tenants/tenant_b/workflow_runs/missing_tenant_run"] = {
        "run_id": "missing_tenant_run",
    }
    with pytest.raises(TenantIsolationError):
        fs_cp.load_latest(tenant_id="tenant_b", run_id="missing_tenant_run")

    # Supervisor node also blocks tenant mismatch between state and profile
    workflow = CVTailoringWorkflow(
        provider=_uncertain_provider(sample_profile, sample_job_intelligence),
        checkpointer=MemoryCheckpointer(),
    )
    mismatched = WorkflowState(
        run_id="run_mismatch",
        tenant_id="tenant_attacker",
        correlation_id="corr_m",
        workflow_type="cv_tailoring",
        profile_evidence=sample_profile,  # belongs to tenant_daniel!
        target_job_intelligence=sample_job_intelligence,
    )
    result = workflow.invoke(mismatched)
    assert result.status == WorkflowStatus.FAILED
    assert any("tenant" in e.lower() and "mismatch" in e.lower() for e in result.errors)
