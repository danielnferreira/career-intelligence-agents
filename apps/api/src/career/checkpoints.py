"""Private immutable checkpoint blobs with API-owned tenant and lease validation."""

import hashlib
import json

from pydantic import Field

from career.models import Entity, StrictModel, now
from career.service import DomainError, Service
from career.workflows import WorkflowControl


class CheckpointInput(StrictModel):
    node_name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    state: dict


def save_checkpoint(service: Service, objects, run_id: str, token: str, input: CheckpointInput):
    if input.state.get("tenant_id") != service.p.tenant_id or input.state.get("run_id") != run_id:
        raise DomainError("SCOPE_MISMATCH", "Checkpoint scope does not match the workflow")
    run = service.get("workflow_runs", run_id)
    if not run:
        raise DomainError("NOT_FOUND", "Run not found")
    WorkflowControl.verify_lease(run.data, token)
    content = json.dumps(input.state, sort_keys=True, ensure_ascii=False).encode()
    if len(content) > 4 * 1024 * 1024:
        raise DomainError("CHECKPOINT_TOO_LARGE", "Checkpoint exceeds the size limit")
    digest = hashlib.sha256(content).hexdigest()
    checkpoint_id = hashlib.sha256(f"{run_id}:{input.node_name}:{digest}".encode()).hexdigest()
    key = f"{service.settings.namespace}/tenants/{service.p.tenant_id}/checkpoints/{run_id}/{checkpoint_id}.json"
    lease = service.begin_upload()
    try:
        objects.put_original(key, content)
        run_key, checkpoint_key = f"workflow_runs/{run_id}", f"checkpoints/{checkpoint_id}"

        def apply(rows):
            current = rows[run_key]
            if not current:
                raise DomainError("NOT_FOUND", "Run not found")
            WorkflowControl.verify_lease(current.data, token)
            record = rows[checkpoint_key] or Entity(
                id=checkpoint_id,
                data={
                    "run_id": run_id,
                    "node_name": input.node_name,
                    "object_key": key,
                    "sha256": digest,
                },
            )
            return {
                checkpoint_key: record,
                run_key: current.model_copy(
                    update={
                        "data": {**current.data, "latest_checkpoint_id": checkpoint_id},
                        "version": current.version + 1,
                        "updated_at": now(),
                    }
                ),
            }

        record = service.repo.transact(service.p, [run_key, checkpoint_key], apply)[checkpoint_key]
        return record.model_dump(mode="json")
    finally:
        service.end_upload(lease)


def load_checkpoint(service: Service, objects, run_id: str, token: str):
    run = service.get("workflow_runs", run_id)
    if not run:
        raise DomainError("NOT_FOUND", "Run not found")
    WorkflowControl.verify_lease(run.data, token)
    checkpoint_id = run.data.get("latest_checkpoint_id")
    if not checkpoint_id:
        return None
    record = service.get("checkpoints", checkpoint_id)
    if not record or record.data["run_id"] != run_id:
        raise DomainError("SCOPE_MISMATCH", "Checkpoint scope is invalid")
    content = objects.read(record.data["object_key"])
    if hashlib.sha256(content).hexdigest() != record.data["sha256"]:
        raise DomainError("INTEGRITY_ERROR", "Checkpoint integrity check failed")
    return {**record.model_dump(mode="json"), "state": json.loads(content)}
