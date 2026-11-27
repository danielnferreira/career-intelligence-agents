"""Discovery & Matching LangGraph StateGraph workflow.

Flow:
  Supervisor -> Discovery (adapters) -> Verification & Dedup -> Job Intelligence
  -> Matching & Gap -> Filter (>= min_fit, default 80%) -> Market Intelligence
"""

from __future__ import annotations

from collections.abc import Sequence

from langgraph.graph import END, START, StateGraph

from agents_runtime.agents.deterministic import (
    aggregate_market_intelligence,
    verify_and_deduplicate_jobs,
)
from agents_runtime.agents.nodes import JobIntelligenceAgent, MatchingGapAgent
from agents_runtime.checkpointer.base import DurableCheckpointer
from agents_runtime.checkpointer.memory import MemoryCheckpointer
from agents_runtime.providers.base import LLMProvider, ProviderError
from agents_runtime.schemas.jobs import JobSourceAdapterProtocol, VerificationStatus
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus


class DiscoveryMatchingWorkflow:
    """Compiled LangGraph StateGraph for authorized job discovery, matching, and market intel."""

    WORKFLOW_NAME = "discovery_matching"

    def __init__(
        self,
        *,
        provider: LLMProvider,
        adapters: Sequence[JobSourceAdapterProtocol],
        checkpointer: DurableCheckpointer | None = None,
    ) -> None:
        self.provider = provider
        self.adapters = list(adapters)
        self.checkpointer = checkpointer or MemoryCheckpointer()
        self.job_intel_agent = JobIntelligenceAgent(provider)
        self.matching_agent = MatchingGapAgent(provider)
        self._graph = self._build_graph()

    def _check_cancelled(self, state: WorkflowState) -> bool:
        return state.cancelled or self.checkpointer.is_cancelled(
            tenant_id=state.tenant_id,
            run_id=state.run_id,
        )

    def _route_after_node(self, state: WorkflowState, next_node: str) -> str:
        if state.status in {WorkflowStatus.CANCELLED, WorkflowStatus.FAILED}:
            return END
        if self._check_cancelled(state):
            return "handle_cancelled"
        return next_node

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
            if state.profile_evidence is None:
                updated = state.model_copy(
                    update={
                        "status": WorkflowStatus.FAILED,
                        "errors": [*state.errors, "Missing ProfileEvidenceBase for matching."],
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
                    "status": WorkflowStatus.RUNNING,
                    "current_node": "supervisor",
                    "completed_nodes": [*state.completed_nodes, "supervisor"],
                }
            )
            self.checkpointer.save(updated, node_name="supervisor")
            return updated.model_dump()

        def discovery_node(state: WorkflowState) -> dict:
            collected = list(state.raw_jobs)
            errors = list(state.errors)
            for adapter in self.adapters:
                try:
                    fetched = adapter.fetch_jobs(state.search_query or None)
                    collected.extend(fetched)
                except Exception as exc:
                    errors.append(f"Adapter '{adapter.source_id}' failed: {exc}")

            updated = state.model_copy(
                update={
                    "raw_jobs": collected,
                    "errors": errors,
                    "current_node": "discovery",
                    "completed_nodes": [*state.completed_nodes, "discovery"],
                }
            )
            self.checkpointer.save(updated, node_name="discovery")
            return updated.model_dump()

        def verification_dedup_node(state: WorkflowState) -> dict:
            verified = verify_and_deduplicate_jobs(state.raw_jobs)
            updated = state.model_copy(
                update={
                    "verified_jobs": verified,
                    "current_node": "verification_dedup",
                    "completed_nodes": [*state.completed_nodes, "verification_dedup"],
                }
            )
            self.checkpointer.save(updated, node_name="verification_dedup")
            return updated.model_dump()

        def job_intelligence_node(state: WorkflowState) -> dict:
            intel_map = dict(state.job_intelligence)
            telemetry = list(state.usage_telemetry)
            errors = list(state.errors)

            for vjob in state.verified_jobs:
                if vjob.is_duplicate or vjob.verification_status != VerificationStatus.ACTIVE:
                    continue
                if self._check_cancelled(state):
                    updated = state.model_copy(
                        update={
                            "job_intelligence": intel_map,
                            "usage_telemetry": telemetry,
                            "status": WorkflowStatus.CANCELLED,
                            "cancelled": True,
                            "current_node": "job_intelligence",
                        }
                    )
                    self.checkpointer.save(updated, node_name="job_intelligence")
                    return updated.model_dump()
                try:
                    intel, usage = self.job_intel_agent.run(
                        verified_job=vjob,
                        run_id=state.run_id,
                        tenant_id=state.tenant_id,
                        correlation_id=state.correlation_id,
                        workflow_name=self.WORKFLOW_NAME,
                    )
                    intel_map[vjob.posting.job_id] = intel
                    telemetry.append(usage)
                except ProviderError as exc:
                    errors.append(f"job_intelligence failed ({exc.error_code}): {exc}")
                    updated = state.model_copy(
                        update={
                            "job_intelligence": intel_map,
                            "usage_telemetry": telemetry,
                            "errors": errors,
                            "status": WorkflowStatus.FAILED,
                            "current_node": "job_intelligence",
                        }
                    )
                    self.checkpointer.save(updated, node_name="job_intelligence")
                    return updated.model_dump()

            updated = state.model_copy(
                update={
                    "job_intelligence": intel_map,
                    "usage_telemetry": telemetry,
                    "errors": errors,
                    "current_node": "job_intelligence",
                    "completed_nodes": [*state.completed_nodes, "job_intelligence"],
                }
            )
            self.checkpointer.save(updated, node_name="job_intelligence")
            return updated.model_dump()

        def matching_gap_node(state: WorkflowState) -> dict:
            assert state.profile_evidence is not None
            reports = dict(state.match_reports)
            telemetry = list(state.usage_telemetry)
            errors = list(state.errors)

            for job_id, intel in state.job_intelligence.items():
                if self._check_cancelled(state):
                    updated = state.model_copy(
                        update={
                            "match_reports": reports,
                            "usage_telemetry": telemetry,
                            "status": WorkflowStatus.CANCELLED,
                            "cancelled": True,
                            "current_node": "matching_gap",
                        }
                    )
                    self.checkpointer.save(updated, node_name="matching_gap")
                    return updated.model_dump()
                try:
                    report, usage = self.matching_agent.run(
                        job_intel=intel,
                        profile=state.profile_evidence,
                        min_fit_threshold=state.min_fit_threshold,
                        run_id=state.run_id,
                        tenant_id=state.tenant_id,
                        correlation_id=state.correlation_id,
                        workflow_name=self.WORKFLOW_NAME,
                    )
                    reports[job_id] = report
                    telemetry.append(usage)
                except ProviderError as exc:
                    errors.append(f"matching_gap failed ({exc.error_code}): {exc}")
                    updated = state.model_copy(
                        update={
                            "match_reports": reports,
                            "usage_telemetry": telemetry,
                            "errors": errors,
                            "status": WorkflowStatus.FAILED,
                            "current_node": "matching_gap",
                        }
                    )
                    self.checkpointer.save(updated, node_name="matching_gap")
                    return updated.model_dump()

            updated = state.model_copy(
                update={
                    "match_reports": reports,
                    "usage_telemetry": telemetry,
                    "errors": errors,
                    "current_node": "matching_gap",
                    "completed_nodes": [*state.completed_nodes, "matching_gap"],
                }
            )
            self.checkpointer.save(updated, node_name="matching_gap")
            return updated.model_dump()

        def filter_shortlist_node(state: WorkflowState) -> dict:
            shortlisted = [
                job_id
                for job_id, report in state.match_reports.items()
                if report.fit_score >= state.min_fit_threshold
            ]
            shortlisted.sort(key=lambda jid: state.match_reports[jid].fit_score, reverse=True)
            updated = state.model_copy(
                update={
                    "shortlisted_job_ids": shortlisted,
                    "current_node": "filter_shortlist",
                    "completed_nodes": [*state.completed_nodes, "filter_shortlist"],
                }
            )
            self.checkpointer.save(updated, node_name="filter_shortlist")
            return updated.model_dump()

        def market_intelligence_node(state: WorkflowState) -> dict:
            report = aggregate_market_intelligence(
                tenant_id=state.tenant_id,
                verified_jobs=state.verified_jobs,
                job_intelligence=state.job_intelligence,
                match_reports=state.match_reports,
                min_fit_threshold=state.min_fit_threshold,
            )
            updated = state.model_copy(
                update={
                    "market_intelligence": report,
                    "status": WorkflowStatus.COMPLETED,
                    "current_node": "market_intelligence",
                    "completed_nodes": [*state.completed_nodes, "market_intelligence"],
                }
            )
            self.checkpointer.save(updated, node_name="market_intelligence")
            return updated.model_dump()

        def handle_cancelled_node(state: WorkflowState) -> dict:
            updated = state.model_copy(
                update={
                    "status": WorkflowStatus.CANCELLED,
                    "cancelled": True,
                    "current_node": "handle_cancelled",
                }
            )
            self.checkpointer.save(updated, node_name="handle_cancelled")
            return updated.model_dump()

        builder.add_node("supervisor", supervisor_node)
        builder.add_node("discovery", discovery_node)
        builder.add_node("verification_dedup", verification_dedup_node)
        builder.add_node("job_intelligence", job_intelligence_node)
        builder.add_node("matching_gap", matching_gap_node)
        builder.add_node("filter_shortlist", filter_shortlist_node)
        builder.add_node("market_intelligence", market_intelligence_node)
        builder.add_node("handle_cancelled", handle_cancelled_node)

        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges(
            "supervisor", lambda s: self._route_after_node(s, "discovery")
        )
        builder.add_conditional_edges(
            "discovery", lambda s: self._route_after_node(s, "verification_dedup")
        )
        builder.add_conditional_edges(
            "verification_dedup", lambda s: self._route_after_node(s, "job_intelligence")
        )
        builder.add_conditional_edges(
            "job_intelligence", lambda s: self._route_after_node(s, "matching_gap")
        )
        builder.add_conditional_edges(
            "matching_gap", lambda s: self._route_after_node(s, "filter_shortlist")
        )
        builder.add_conditional_edges(
            "filter_shortlist", lambda s: self._route_after_node(s, "market_intelligence")
        )
        builder.add_edge("market_intelligence", END)
        builder.add_edge("handle_cancelled", END)

        return builder.compile()

    def invoke(self, initial_state: WorkflowState) -> WorkflowState:
        """Execute the Discovery & Matching StateGraph and return the final WorkflowState."""
        raw_out = self._graph.invoke(initial_state)
        return WorkflowState.model_validate(raw_out)
