from agents_runtime.checkpointer.base import (
    CheckpointRecord,
    DurableCheckpointer,
    TenantIsolationError,
)
from agents_runtime.schemas.workflow import WorkflowState

from career_worker.client import WorkClient


class ApiCheckpointer(DurableCheckpointer):
    def __init__(self, client: WorkClient):
        self.client = client

    def check_scope(self, tenant_id: str, run_id: str):
        if (tenant_id, run_id) != (self.client.event["tenant_id"], self.client.event["run_id"]):
            raise TenantIsolationError("Checkpoint scope does not match the work capability")

    def save(self, state: WorkflowState, *, node_name: str) -> CheckpointRecord:
        self.check_scope(state.tenant_id, state.run_id)
        self.client.heartbeat()
        row = self.client.json(
            "POST",
            "/internal/work/checkpoint",
            json={"node_name": node_name, "state": state.model_dump(mode="json")},
        )
        self.client.json(
            "POST",
            f"/internal/work/agents/{row['id']}",
            json={
                "run_id": state.run_id,
                "agent": node_name,
                "state": "failed" if state.status == "failed" else "succeeded",
                "started_at": row["created_at"],
                "completed_at": row["created_at"],
            },
        )
        return CheckpointRecord(
            checkpoint_id=row["id"],
            run_id=state.run_id,
            tenant_id=state.tenant_id,
            correlation_id=state.correlation_id,
            node_name=node_name,
            state=state,
            created_at=row["created_at"],
        )

    def load_latest(self, *, tenant_id: str, run_id: str) -> CheckpointRecord | None:
        self.check_scope(tenant_id, run_id)
        row = self.client.json("GET", "/internal/work/checkpoint")
        if not row:
            return None
        return CheckpointRecord(
            checkpoint_id=row["id"],
            run_id=run_id,
            tenant_id=tenant_id,
            correlation_id=row["state"]["correlation_id"],
            node_name=row["data"]["node_name"],
            state=WorkflowState.model_validate(row["state"]),
            created_at=row["created_at"],
        )

    def list_checkpoints(self, *, tenant_id: str, run_id: str) -> list[CheckpointRecord]:
        self.check_scope(tenant_id, run_id)
        # The worker only needs the latest state; full history remains private in API storage.
        row = self.load_latest(tenant_id=tenant_id, run_id=run_id)
        return [row] if row else []

    def mark_cancelled(self, *, tenant_id: str, run_id: str, reason: str | None = None):
        self.check_scope(tenant_id, run_id)
        raise PermissionError("Only the authenticated owner may request cancellation")

    def is_cancelled(self, *, tenant_id: str, run_id: str) -> bool:
        self.check_scope(tenant_id, run_id)
        self.client.heartbeat()  # Rejects cancellation, expired leases, deletion and kill switch.
        return False
