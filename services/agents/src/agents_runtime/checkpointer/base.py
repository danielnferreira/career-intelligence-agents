"""Durable LangGraph checkpointer abstractions with strict multi-tenant isolation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from agents_runtime.schemas.workflow import WorkflowState


class TenantIsolationError(PermissionError):
    """Raised when an operation attempts to access another tenant's run or checkpoint."""


class RunNotFoundError(KeyError):
    """Raised when attempting to mutate/cancel a workflow run that does not exist."""


class CheckpointRecord(BaseModel):
    """Immutable snapshot of a WorkflowState at a node boundary."""

    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    tenant_id: str = Field(..., min_length=1)
    correlation_id: str = Field(..., min_length=1)
    node_name: str = Field(..., min_length=1)
    state: WorkflowState
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DurableCheckpointer(ABC):
    """Tenant-scoped checkpointer supporting pause/resume (HITL) and cancellation."""

    @abstractmethod
    def save(self, state: WorkflowState, *, node_name: str) -> CheckpointRecord:
        """Persist a new checkpoint for (tenant_id, run_id)."""
        ...

    @abstractmethod
    def load_latest(self, *, tenant_id: str, run_id: str) -> CheckpointRecord | None:
        """Load the latest checkpoint for (tenant_id, run_id). Must enforce tenant isolation."""
        ...

    @abstractmethod
    def list_checkpoints(self, *, tenant_id: str, run_id: str) -> list[CheckpointRecord]:
        """Return ordered checkpoints for (tenant_id, run_id)."""
        ...

    @abstractmethod
    def mark_cancelled(self, *, tenant_id: str, run_id: str, reason: str | None = None) -> None:
        """Atomically mark a run as cancelled for the given tenant."""
        ...

    @abstractmethod
    def is_cancelled(self, *, tenant_id: str, run_id: str) -> bool:
        """Check whether a run has been cancelled."""
        ...
