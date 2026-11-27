"""CV Tailoring & Independent Fact QA LangGraph StateGraph workflow.

Flow:
  Supervisor -> Select Base CV (PT/EN) -> CV Architect -> ATS Optimizer -> Fact QA
  Conditional edge after Fact QA:
    - PASS -> finalize_ready (ready_for_document_renderer = True)
    - BLOCKED & revision_count < max_revisions -> cv_architect (bounded retry)
    - BLOCKED & revision_count >= max_revisions -> human_review_interrupt
    - NEEDS_HUMAN_REVIEW -> human_review_interrupt

Manual-only invariant: NO node submits applications or transmits candidate data to recruiters.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agents_runtime.agents.deterministic import select_base_cv
from agents_runtime.agents.nodes import ATSOptimizerAgent, CVArchitectAgent, FactQAAgent
from agents_runtime.checkpointer.base import DurableCheckpointer
from agents_runtime.checkpointer.memory import MemoryCheckpointer
from agents_runtime.providers.base import LLMProvider, ProviderError
from agents_runtime.schemas.cv import FactQAVerdict
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus


class CVTailoringWorkflow:
    """Compiled LangGraph StateGraph for truthful CV adaptation and independent Fact QA."""

    WORKFLOW_NAME = "cv_tailoring"

    def __init__(
        self,
        *,
        provider: LLMProvider,
        checkpointer: DurableCheckpointer | None = None,
        use_llm_fact_qa: bool = True,
    ) -> None:
        self.provider = provider
        self.checkpointer = checkpointer or MemoryCheckpointer()
        self.cv_architect = CVArchitectAgent(provider)
        self.ats_optimizer = ATSOptimizerAgent()
        self.fact_qa = FactQAAgent(provider if use_llm_fact_qa else None)
        self._graph = self._build_graph()

    def _check_cancelled(self, state: WorkflowState) -> bool:
        return state.cancelled or self.checkpointer.is_cancelled(
            tenant_id=state.tenant_id,
            run_id=state.run_id,
        )

    def _route_linear(self, state: WorkflowState, next_node: str) -> str:
        if state.status in {WorkflowStatus.CANCELLED, WorkflowStatus.FAILED}:
            return END
        if self._check_cancelled(state):
            return "handle_cancelled"
        return next_node

    def _route_after_fact_qa(self, state: WorkflowState) -> str:
        if state.status in {WorkflowStatus.CANCELLED, WorkflowStatus.FAILED}:
            return END
        if self._check_cancelled(state):
            return "handle_cancelled"
        if state.fact_qa_report is None:
            return "human_review_interrupt"
        verdict = state.fact_qa_report.verdict
        if verdict == FactQAVerdict.PASS:
            return "finalize_ready"
        if verdict == FactQAVerdict.BLOCKED and state.revision_count < state.max_revisions:
            return "cv_architect"
        return "human_review_interrupt"

    def _build_graph(self):
        builder: StateGraph[WorkflowState] = StateGraph(WorkflowState)

        def supervisor_node(state: WorkflowState) -> dict:
            if self._check_cancelled(state):
                updated = state.model_copy(
                    update={
                        "status": WorkflowStatus.CANCELLED,
                        "cancelled": True,
                        "current_node": "supervisor",
                    }
                )
                self.checkpointer.save(updated, node_name="supervisor")
                return updated.model_dump()
            if state.profile_evidence is None or state.target_job_intelligence is None:
                updated = state.model_copy(
                    update={
                        "status": WorkflowStatus.FAILED,
                        "errors": [
                            *state.errors,
                            "Missing profile_evidence or target_job_intelligence.",
                        ],
                        "current_node": "supervisor",
                    }
                )
                self.checkpointer.save(updated, node_name="supervisor")
                return updated.model_dump()
            if state.profile_evidence.tenant_id != state.tenant_id:
                updated = state.model_copy(
                    update={
                        "status": WorkflowStatus.FAILED,
                        "errors": [
                            *state.errors,
                            "Tenant mismatch between WorkflowState and ProfileEvidenceBase.",
                        ],
                        "current_node": "supervisor",
                    }
                )
                self.checkpointer.save(updated, node_name="supervisor")
                return updated.model_dump()

            updated = state.model_copy(
                update={
                    "workflow_type": "cv_tailoring",
                    "status": WorkflowStatus.RUNNING,
                    "ready_for_document_renderer": False,
                    "current_node": "supervisor",
                    "completed_nodes": [*state.completed_nodes, "supervisor"],
                }
            )
            self.checkpointer.save(updated, node_name="supervisor")
            return updated.model_dump()

        def select_base_cv_node(state: WorkflowState) -> dict:
            assert state.profile_evidence is not None
            assert state.target_job_intelligence is not None
            cv_id, lang, filename = select_base_cv(
                state.profile_evidence,
                state.target_job_intelligence,
            )
            updated = state.model_copy(
                update={
                    "selected_base_cv_id": cv_id,
                    "selected_base_cv_language": lang,
                    "selected_base_cv_filename": filename,
                    "current_node": "select_base_cv",
                    "completed_nodes": [*state.completed_nodes, "select_base_cv"],
                }
            )
            self.checkpointer.save(updated, node_name="select_base_cv")
            return updated.model_dump()

        def cv_architect_node(state: WorkflowState) -> dict:
            assert state.profile_evidence is not None
            assert state.target_job_intelligence is not None
            assert state.selected_base_cv_id is not None
            assert state.selected_base_cv_language is not None
            assert state.selected_base_cv_filename is not None

            next_revision = state.revision_count + 1
            try:
                patch, usage = self.cv_architect.run(
                    job_intel=state.target_job_intelligence,
                    profile=state.profile_evidence,
                    base_cv_id=state.selected_base_cv_id,
                    target_language=state.selected_base_cv_language,
                    target_filename=state.selected_base_cv_filename,
                    revision=next_revision,
                    prior_qa_report=state.fact_qa_report,
                    human_feedback=state.human_feedback,
                    run_id=state.run_id,
                    tenant_id=state.tenant_id,
                    correlation_id=state.correlation_id,
                    workflow_name=self.WORKFLOW_NAME,
                )
            except ProviderError as exc:
                updated = state.model_copy(
                    update={
                        "status": WorkflowStatus.FAILED,
                        "errors": [*state.errors, f"cv_architect failed ({exc.error_code}): {exc}"],
                        "current_node": "cv_architect",
                    }
                )
                self.checkpointer.save(updated, node_name="cv_architect")
                return updated.model_dump()

            updated = state.model_copy(
                update={
                    "cv_patch": patch,
                    "revision_count": next_revision,
                    "usage_telemetry": [*state.usage_telemetry, usage],
                    "current_node": "cv_architect",
                    "completed_nodes": [*state.completed_nodes, "cv_architect"],
                }
            )
            self.checkpointer.save(updated, node_name="cv_architect")
            return updated.model_dump()

        def ats_optimizer_node(state: WorkflowState) -> dict:
            assert state.profile_evidence is not None
            assert state.target_job_intelligence is not None
            assert state.cv_patch is not None
            ats_report = self.ats_optimizer.run(
                job_intel=state.target_job_intelligence,
                profile=state.profile_evidence,
                cv_patch=state.cv_patch,
            )
            updated = state.model_copy(
                update={
                    "ats_report": ats_report,
                    "current_node": "ats_optimizer",
                    "completed_nodes": [*state.completed_nodes, "ats_optimizer"],
                }
            )
            self.checkpointer.save(updated, node_name="ats_optimizer")
            return updated.model_dump()

        def fact_qa_node(state: WorkflowState) -> dict:
            assert state.profile_evidence is not None
            assert state.cv_patch is not None
            try:
                qa_report, usage = self.fact_qa.run(
                    cv_patch=state.cv_patch,
                    profile=state.profile_evidence,
                    run_id=state.run_id,
                    tenant_id=state.tenant_id,
                    correlation_id=state.correlation_id,
                    workflow_name=self.WORKFLOW_NAME,
                )
            except ProviderError as exc:
                updated = state.model_copy(
                    update={
                        "status": WorkflowStatus.FAILED,
                        "errors": [*state.errors, f"fact_qa failed ({exc.error_code}): {exc}"],
                        "current_node": "fact_qa",
                    }
                )
                self.checkpointer.save(updated, node_name="fact_qa")
                return updated.model_dump()

            telemetry = (
                [*state.usage_telemetry, usage]
                if usage is not None
                else list(state.usage_telemetry)
            )
            updated = state.model_copy(
                update={
                    "fact_qa_report": qa_report,
                    "usage_telemetry": telemetry,
                    "current_node": "fact_qa",
                    "completed_nodes": [*state.completed_nodes, "fact_qa"],
                }
            )
            self.checkpointer.save(updated, node_name="fact_qa")
            return updated.model_dump()

        def human_review_interrupt_node(state: WorkflowState) -> dict:
            updated = state.model_copy(
                update={
                    "status": WorkflowStatus.AWAITING_HUMAN,
                    "awaiting_human_review": True,
                    "ready_for_document_renderer": False,
                    "current_node": "human_review_interrupt",
                    "completed_nodes": [*state.completed_nodes, "human_review_interrupt"],
                }
            )
            self.checkpointer.save(updated, node_name="human_review_interrupt")
            return updated.model_dump()

        def finalize_ready_node(state: WorkflowState) -> dict:
            updated = state.model_copy(
                update={
                    "status": WorkflowStatus.COMPLETED,
                    "awaiting_human_review": False,
                    "ready_for_document_renderer": True,
                    "current_node": "finalize_ready",
                    "completed_nodes": [*state.completed_nodes, "finalize_ready"],
                }
            )
            self.checkpointer.save(updated, node_name="finalize_ready")
            return updated.model_dump()

        def handle_cancelled_node(state: WorkflowState) -> dict:
            updated = state.model_copy(
                update={
                    "status": WorkflowStatus.CANCELLED,
                    "cancelled": True,
                    "ready_for_document_renderer": False,
                    "current_node": "handle_cancelled",
                }
            )
            self.checkpointer.save(updated, node_name="handle_cancelled")
            return updated.model_dump()

        builder.add_node("supervisor", supervisor_node)
        builder.add_node("select_base_cv", select_base_cv_node)
        builder.add_node("cv_architect", cv_architect_node)
        builder.add_node("ats_optimizer", ats_optimizer_node)
        builder.add_node("fact_qa", fact_qa_node)
        builder.add_node("human_review_interrupt", human_review_interrupt_node)
        builder.add_node("finalize_ready", finalize_ready_node)
        builder.add_node("handle_cancelled", handle_cancelled_node)

        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges(
            "supervisor", lambda s: self._route_linear(s, "select_base_cv")
        )
        builder.add_conditional_edges(
            "select_base_cv", lambda s: self._route_linear(s, "cv_architect")
        )
        builder.add_conditional_edges(
            "cv_architect", lambda s: self._route_linear(s, "ats_optimizer")
        )
        builder.add_conditional_edges("ats_optimizer", lambda s: self._route_linear(s, "fact_qa"))
        builder.add_conditional_edges("fact_qa", self._route_after_fact_qa)
        builder.add_edge("human_review_interrupt", END)
        builder.add_edge("finalize_ready", END)
        builder.add_edge("handle_cancelled", END)

        return builder.compile()

    def invoke(self, initial_state: WorkflowState) -> WorkflowState:
        """Execute the CV Tailoring & QA StateGraph."""
        raw_out = self._graph.invoke(initial_state)
        return WorkflowState.model_validate(raw_out)

    def resume_human_review(
        self,
        *,
        tenant_id: str,
        run_id: str,
        approved: bool,
        feedback: str | None = None,
    ) -> WorkflowState:
        """Resume a paused Human-in-the-Loop checkpoint with strict tenant isolation.

        Safety invariant: a BLOCKED FactQAReport (fabricated claim) can NEVER be rubber-stamped
        straight to ready_for_document_renderer; it must either be cancelled or revised.
        """
        record = self.checkpointer.load_latest(tenant_id=tenant_id, run_id=run_id)
        if record is None:
            raise KeyError(f"No checkpoint found for tenant '{tenant_id}' and run '{run_id}'.")

        state = record.state
        if state.status != WorkflowStatus.AWAITING_HUMAN:
            raise ValueError(
                f"Run '{run_id}' is in status '{state.status.value}', not awaiting human review."
            )

        if self.checkpointer.is_cancelled(tenant_id=tenant_id, run_id=run_id):
            cancelled_state = state.model_copy(
                update={
                    "status": WorkflowStatus.CANCELLED,
                    "cancelled": True,
                    "awaiting_human_review": False,
                    "ready_for_document_renderer": False,
                }
            )
            self.checkpointer.save(cancelled_state, node_name="resume_cancelled")
            return cancelled_state

        if not approved:
            rejected_state = state.model_copy(
                update={
                    "status": WorkflowStatus.CANCELLED,
                    "cancelled": True,
                    "awaiting_human_review": False,
                    "human_approved": False,
                    "human_feedback": feedback,
                    "ready_for_document_renderer": False,
                }
            )
            self.checkpointer.save(rejected_state, node_name="human_rejected")
            return rejected_state

        # Non-bypassable Fact QA gate: blocking fabricated claims cannot be approved as-is
        if (
            state.fact_qa_report is not None
            and state.fact_qa_report.verdict == FactQAVerdict.BLOCKED
        ):
            blocked_state = state.model_copy(
                update={
                    "status": WorkflowStatus.FAILED,
                    "awaiting_human_review": False,
                    "human_approved": False,
                    "human_feedback": feedback,
                    "ready_for_document_renderer": False,
                    "errors": [
                        *state.errors,
                        "Cannot approve CV patch with BLOCKED Fact QA findings; remove fabricated claims first.",
                    ],
                }
            )
            self.checkpointer.save(blocked_state, node_name="fact_qa_gate_enforced")
            return blocked_state

        approved_state = state.model_copy(
            update={
                "status": WorkflowStatus.COMPLETED,
                "awaiting_human_review": False,
                "human_approved": True,
                "human_feedback": feedback,
                "ready_for_document_renderer": True,
                "current_node": "human_approved",
                "completed_nodes": [*state.completed_nodes, "human_approved"],
            }
        )
        self.checkpointer.save(approved_state, node_name="human_approved")
        return approved_state
