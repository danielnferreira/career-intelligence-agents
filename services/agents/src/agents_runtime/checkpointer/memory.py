"""In-memory tenant-scoped checkpointer for fast local unit tests."""

from __future__ import annotations

from uuid import uuid4

from agents_runtime.checkpointer.base import (
    CheckpointRecord,
    DurableCheckpointer,
    TenantIsolationError,
)
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus


class MemoryCheckpointer(DurableCheckpointer):
    """Thread-safe-enough local checkpointer enforcing strict tenant_id isolation."""

    def __init__(self) -> None:
        self._checkpoints: dict[tuple[str, str], list[CheckpointRecord]] = {}
        self._run_owner: dict[str, str] = {}
        self._cancelled: dict[tuple[str, str], str | None] = {}

    def _assert_tenant_access(self, tenant_id: str, run_id: str) -> None:
        owner = self._run_owner.get(run_id)
        if owner is not None and owner != tenant_id:
            raise TenantIsolationError(
                f"Tenant '{tenant_id}' is not authorized to access run '{run_id}'."
            )

    def save(self, state: WorkflowState, *, node_name: str) -> CheckpointRecord:
        self._assert_tenant_access(state.tenant_id, state.run_id)
        self._run_owner[state.run_id] = state.tenant_id
        record = CheckpointRecord(
            checkpoint_id=f"chk_{uuid4().hex[:12]}",
            run_id=state.run_id,
            tenant_id=state.tenant_id,
            correlation_id=state.correlation_id,
            node_name=node_name,
            state=state.model_copy(deep=True),
        )
        key = (state.tenant_id, state.run_id)
        self._checkpoints.setdefault(key, []).append(record)
        return record

    def load_latest(self, *, tenant_id: str, run_id: str) -> CheckpointRecord | None:
        self._assert_tenant_access(tenant_id, run_id)
        items = self._checkpoints.get((tenant_id, run_id), [])
        return items[-1].model_copy(deep=True) if items else None

    def list_checkpoints(self, *, tenant_id: str, run_id: str) -> list[CheckpointRecord]:
        self._assert_tenant_access(tenant_id, run_id)
        return [
            item.model_copy(deep=True) for item in self._checkpoints.get((tenant_id, run_id), [])
        ]

    def mark_cancelled(self, *, tenant_id: str, run_id: str, reason: str | None = None) -> None:
        self._assert_tenant_access(tenant_id, run_id)
        self._run_owner[run_id] = tenant_id
        self._cancelled[(tenant_id, run_id)] = reason or "cancelled_by_user"
        latest = self.load_latest(tenant_id=tenant_id, run_id=run_id)
        if latest is not None:
            updated = latest.state.model_copy(
                update={"cancelled": True, "status": WorkflowStatus.CANCELLED}
            )
            self.save(updated, node_name="cancelled")

    def is_cancelled(self, *, tenant_id: str, run_id: str) -> bool:
        self._assert_tenant_access(tenant_id, run_id)
        return (tenant_id, run_id) in self._cancelled
