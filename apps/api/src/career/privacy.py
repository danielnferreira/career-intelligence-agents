"""Resumable bounded privacy operations, independent of the AI runtime."""

import hashlib
import json

from career.models import Entity, now
from career.repository import Conflict
from career.service import DomainError, Service
from career.storage import ObjectStorage

EXPORT_COLLECTIONS = (
    "profiles",
    "profile_versions",
    "evidence",
    "resume_templates",
    "resume_versions",
    "jobs",
    "job_sources",
    "job_snapshots",
    "requirements",
    "match_assessments",
    "workflow_runs",
    "agent_runs",
    "applications",
    "search_preferences",
    "market_insights",
    "usage_events",
    "checkpoints",
    "llm_reservations",
    "ai_quotas",
    "audit_events",
    "tenants",
    "users",
)


class Privacy:
    def __init__(self, service: Service, objects: ObjectStorage | None = None):
        self.s, self.objects = service, objects

    def erase_identity(self, operation_id: str):
        from firebase_admin import auth

        from career.auth import firebase_app

        control = self.s.repo.get(self.s.p, "control", "privacy")
        if (
            not control
            or control.data.get("operation_id") != operation_id
            or control.data.get("state") != "erased"
        ):
            raise DomainError("NOT_READY", "Stored data must be erased before identity deletion")
        if control.data.get("identity_erased"):
            return control
        try:
            auth.delete_user(self.s.p.user_id, app=firebase_app())
        except auth.UserNotFoundError:
            pass

        def mark(rows):
            old = rows["control/privacy"]
            if not old or old.data.get("operation_id") != operation_id:
                raise Conflict("Erasure operation changed")
            return {
                "control/privacy": old.model_copy(
                    update={"data": {**old.data, "identity_erased": True}}
                )
            }

        return self.s.repo.transact(self.s.p, ["control/privacy"], mark, allow_locked=True)[
            "control/privacy"
        ]

    def request(self, kind: str, key: str) -> Entity:
        if kind not in ("export", "erase") or not 8 <= len(key) <= 128:
            raise DomainError(
                "INVALID_INPUT", "Valid privacy operation and idempotency key required"
            )
        operation = hashlib.sha256(f"{kind}:{key}".encode()).hexdigest()
        target = f"privacy_runs/{operation}"

        def apply(rows):
            old = rows[target]
            if old:
                return {target: old}
            control = rows["control/privacy"]
            if control and control.data.get("state") != "active":
                raise DomainError("ACCOUNT_LOCKED", "Account erasure is already in progress")
            changes = {
                target: Entity(
                    id=operation,
                    data={
                        "kind": kind,
                        "state": "queued",
                        "collection_index": 0,
                        "cursor": "",
                        "parts": [],
                    },
                )
            }
            if kind == "erase":
                changes["control/privacy"] = Entity(
                    id="privacy",
                    data={
                        "state": "deleting",
                        "operation_id": operation,
                        "requested_at": now().isoformat(),
                    },
                )
            return changes

        row = self.s.repo.transact(self.s.p, [target], apply, allow_locked=kind == "erase")[target]
        self.s.schedule(row, kind)
        return row

    def export_step(self, operation_id: str) -> Entity:
        if self.objects is None:
            raise DomainError("STORAGE_REQUIRED", "Private storage is required")
        self.s.ensure_active()
        operation = self.s.repo.get(self.s.p, "privacy_runs", operation_id)
        if not operation or operation.data.get("kind") != "export":
            raise DomainError("NOT_FOUND", "Export not found")
        if operation.data["state"] == "completed":
            return operation
        index = operation.data["collection_index"]
        data = dict(operation.data)
        if index >= len(EXPORT_COLLECTIONS):
            data["state"] = "completed"
            data["completed_at"] = now().isoformat()
        else:
            kind = EXPORT_COLLECTIONS[index]
            rows = self.s.repo.list(self.s.p, kind, data["cursor"], 20)
            if rows:
                payload = json.dumps(
                    {
                        "schema_version": "1.0",
                        "collection": kind,
                        "records": [row.model_dump(mode="json") for row in rows],
                    },
                    ensure_ascii=False,
                ).encode()
                digest = hashlib.sha256(payload).hexdigest()
                key = f"{self.s.settings.namespace}/tenants/{self.s.p.tenant_id}/exports/{operation_id}/{kind}-{rows[-1].id}-{digest}.json"
                self.objects.put_original(key, payload)
                data["parts"] = [*data["parts"], {"key": key, "sha256": digest, "collection": kind}]
                data["cursor"] = rows[-1].id
            else:
                data.update(collection_index=index + 1, cursor="")
        # Persist only if no concurrent executor advanced this operation.
        target = f"privacy_runs/{operation_id}"

        def advance(rows):
            old = rows[target]
            if not old or old.version != operation.version:
                raise Conflict("Export progress changed")
            return {
                target: old.model_copy(
                    update={"data": data, "version": old.version + 1, "updated_at": now()}
                )
            }

        return self.s.repo.transact(self.s.p, [target], advance)[target]

    def erase_step(self, operation_id: str) -> Entity:
        if self.objects is None:
            raise DomainError("STORAGE_REQUIRED", "Private storage is required")
        control = self.s.repo.get(self.s.p, "control", "privacy")
        if not control or control.data.get("operation_id") != operation_id:
            raise DomainError("NOT_FOUND", "Erasure operation not found")
        if control.data["state"] == "erased":
            return control
        # Blob producers must hold a bounded upload lease. Wait for in-flight writes before erase.
        leases = self.s.repo.get(self.s.p, "control", "uploads")
        if leases and any(value > now().isoformat() for value in leases.data.values()):
            raise DomainError("WAITING_FOR_UPLOADS", "Waiting for in-flight uploads")
        removed = self.objects.delete_prefix_page(
            f"{self.s.settings.namespace}/tenants/{self.s.p.tenant_id}/", 100
        )
        if removed:
            return control
        # Remove the pre-integration documents-service prefix, including old generations.
        if self.objects.delete_prefix_page(f"tenants/{self.s.p.tenant_id}/", 100):
            return control
        if self.s.repo.erase_page(self.s.p, 100):
            return control
        target = "control/privacy"

        def finish(rows):
            current = rows[target]
            if not current or current.data.get("operation_id") != operation_id:
                raise Conflict("Erasure state changed")
            return {
                target: Entity(
                    id="privacy",
                    data={
                        "state": "erased",
                        "operation_id": operation_id,
                        "completed_at": now().isoformat(),
                        "external_retention": "Provider soft-delete, backups and external service records require configured lifecycle/erasure hooks",
                    },
                )
            }

        return self.s.repo.transact(self.s.p, [target], finish, allow_locked=True)[target]

    def export_part(self, operation_id: str, index: int) -> bytes:
        if self.objects is None:
            raise DomainError("STORAGE_REQUIRED", "Private storage is required")
        operation = self.s.get("privacy_runs", operation_id)
        if (
            not operation
            or operation.data.get("kind") != "export"
            or operation.data["state"] != "completed"
        ):
            raise DomainError("NOT_READY", "Export is not complete")
        if index < 0 or index >= len(operation.data["parts"]):
            raise DomainError("NOT_FOUND", "Export part not found")
        part = operation.data["parts"][index]
        content = self.objects.read(part["key"])
        if hashlib.sha256(content).hexdigest() != part["sha256"]:
            raise DomainError("INTEGRITY_ERROR", "Export integrity check failed")
        return content
