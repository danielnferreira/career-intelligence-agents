"""Firestore-backed durable checkpointer for Cloud Run / GCP production."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import structlog

from agents_runtime.checkpointer.base import (
    CheckpointRecord,
    DurableCheckpointer,
    RunNotFoundError,
    TenantIsolationError,
)
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus

logger = structlog.get_logger("agents_runtime.checkpointer.firestore")


class FirestoreCheckpointer(DurableCheckpointer):
    """Stores workflow runs and checkpoints in Google Cloud Firestore.

    Collection hierarchy:
      `tenants/{tenant_id}/workflow_runs/{run_id}` (run metadata + cancel flag)
      `tenants/{tenant_id}/workflow_runs/{run_id}/checkpoints/{checkpoint_id}`
    """

    def __init__(
        self,
        *,
        project_id: str | None = None,
        database: str = "(default)",
        client: Any | None = None,
    ) -> None:
        self.project_id = project_id or os.getenv("GCP_PROJECT_ID", "your-gcp-project-id")
        self.database = database
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            from google.cloud import firestore

            self._client = firestore.Client(project=self.project_id, database=self.database)
        return self._client

    def _run_doc(self, tenant_id: str, run_id: str) -> Any:
        return (
            self._get_client()
            .collection("tenants")
            .document(tenant_id)
            .collection("workflow_runs")
            .document(run_id)
        )

    def _verify_owner(self, doc_snapshot: Any, tenant_id: str, run_id: str) -> None:
        if doc_snapshot is not None and getattr(doc_snapshot, "exists", False):
            data = doc_snapshot.to_dict() or {}
            stored_tenant = data.get("tenant_id")
            # Fail-closed on both missing and mismatched tenant_id
            if not stored_tenant or stored_tenant != tenant_id:
                raise TenantIsolationError(
                    f"Tenant '{tenant_id}' is not authorized to access run '{run_id}'."
                )

    def save(self, state: WorkflowState, *, node_name: str) -> CheckpointRecord:
        run_ref = self._run_doc(state.tenant_id, state.run_id)
        snapshot = run_ref.get()
        self._verify_owner(snapshot, state.tenant_id, state.run_id)

        checkpoint_id = f"chk_{datetime.now(UTC).strftime('%Y%m%d%H%M%S%f')}_{uuid4().hex[:6]}"
        record = CheckpointRecord(
            checkpoint_id=checkpoint_id,
            run_id=state.run_id,
            tenant_id=state.tenant_id,
            correlation_id=state.correlation_id,
            node_name=node_name,
            state=state.model_copy(deep=True),
        )
        run_ref.set(
            {
                "run_id": state.run_id,
                "tenant_id": state.tenant_id,
                "correlation_id": state.correlation_id,
                "workflow_type": state.workflow_type,
                "status": state.status.value,
                "cancelled": state.cancelled,
                "latest_checkpoint_id": checkpoint_id,
                "updated_at": record.created_at.isoformat(),
            },
            merge=True,
        )
        run_ref.collection("checkpoints").document(checkpoint_id).set(
            record.model_dump(mode="json")
        )
        logger.info(
            "checkpoint_saved",
            tenant_id=state.tenant_id,
            run_id=state.run_id,
            checkpoint_id=checkpoint_id,
            node_name=node_name,
        )
        return record

    def load_latest(self, *, tenant_id: str, run_id: str) -> CheckpointRecord | None:
        run_ref = self._run_doc(tenant_id, run_id)
        snapshot = run_ref.get()
        if not snapshot or not getattr(snapshot, "exists", False):
            return None
        self._verify_owner(snapshot, tenant_id, run_id)
        data = snapshot.to_dict() or {}
        latest_id = data.get("latest_checkpoint_id")
        if not latest_id:
            return None
        chk_snap = run_ref.collection("checkpoints").document(latest_id).get()
        if not chk_snap or not getattr(chk_snap, "exists", False):
            return None
        return CheckpointRecord.model_validate(chk_snap.to_dict())

    def list_checkpoints(self, *, tenant_id: str, run_id: str) -> list[CheckpointRecord]:
        run_ref = self._run_doc(tenant_id, run_id)
        snapshot = run_ref.get()
        if not snapshot or not getattr(snapshot, "exists", False):
            return []
        self._verify_owner(snapshot, tenant_id, run_id)
        docs = run_ref.collection("checkpoints").stream()
        records = [CheckpointRecord.model_validate(doc.to_dict()) for doc in docs]
        records.sort(key=lambda r: r.created_at)
        return records

    def mark_cancelled(self, *, tenant_id: str, run_id: str, reason: str | None = None) -> None:
        run_ref = self._run_doc(tenant_id, run_id)
        snapshot = run_ref.get()
        if not snapshot or not getattr(snapshot, "exists", False):
            raise RunNotFoundError(
                f"Cannot cancel unknown run '{run_id}' for tenant '{tenant_id}'."
            )
        self._verify_owner(snapshot, tenant_id, run_id)
        run_ref.set(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "cancelled": True,
                "status": WorkflowStatus.CANCELLED.value,
                "cancel_reason": reason or "cancelled_by_user",
                "updated_at": datetime.now(UTC).isoformat(),
            },
            merge=True,
        )

    def is_cancelled(self, *, tenant_id: str, run_id: str) -> bool:
        run_ref = self._run_doc(tenant_id, run_id)
        snapshot = run_ref.get()
        if not snapshot or not getattr(snapshot, "exists", False):
            return False
        self._verify_owner(snapshot, tenant_id, run_id)
        data = snapshot.to_dict() or {}
        return bool(data.get("cancelled", False))
