import builtins
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from google.api_core.exceptions import Aborted
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from career.models import Entity, Principal


class Conflict(Exception):
    pass


class AccountLocked(Exception):
    pass


@dataclass
class QuerySpec:
    limit: int
    filters: builtins.list[tuple[str, str, Any]] = field(default_factory=list)
    order: str = "id"
    descending: bool = False
    after: dict[str, Any] | None = None
    projection: builtins.list[str] | None = None


class Repository(Protocol):
    def get(self, p: Principal, kind: str, key: str) -> Entity | None: ...
    def list(self, p: Principal, kind: str, after: str, limit: int) -> builtins.list[Entity]: ...
    def atomic(
        self,
        p: Principal,
        kind: str,
        key: str,
        change: Callable[[Entity | None], Entity],
        audit: dict[str, Any],
    ) -> Entity: ...
    def query(self, p: Principal, kind: str, spec: QuerySpec) -> builtins.list[Entity]: ...
    def transact(
        self,
        p: Principal,
        keys: builtins.list[str],
        change: Callable[[dict[str, Entity | None]], dict[str, Entity | None]],
        *,
        allow_locked: bool = False,
    ) -> dict[str, Entity]: ...
    def erase_page(self, p: Principal, limit: int) -> int: ...
    def aggregate(
        self,
        p: Principal,
        kind: str,
        filters: builtins.list[tuple[str, str, Any]],
        sums: dict[str, str],
    ) -> dict[str, float]: ...
    def ai_paused(self) -> bool: ...


class FirestoreRepository:
    def __init__(self, project: str, database: str, namespace: str):
        self.client = firestore.Client(project=project, database=database)
        self.namespace = namespace

    def ai_paused(self) -> bool:
        try:
            snapshot = self.client.document("config/ai_control").get()
            return not snapshot.exists or (snapshot.to_dict() or {}).get("paused") is not False
        except Exception:
            return True

    def reference(self, p: Principal, key: str):
        kind, document = key.split("/")
        if kind == "@quota":
            return self.client.document(f"environments/{self.namespace}/ai_quotas/{document}")
        if kind == "@config":
            return self.client.document(f"config/{document}")
        return self.collection(p, kind).document(document)

    def collection(self, p: Principal, kind: str):
        return (
            self.client.collection("environments")
            .document(self.namespace)
            .collection("tenants")
            .document(p.tenant_id)
            .collection(kind)
        )

    def get(self, p: Principal, kind: str, key: str) -> Entity | None:
        snapshot = self.collection(p, kind).document(key).get()
        return Entity.model_validate(snapshot.to_dict()) if snapshot.exists else None

    def list(self, p: Principal, kind: str, after: str, limit: int) -> builtins.list[Entity]:
        query = self.collection(p, kind).order_by("id").limit(limit)
        if after:
            query = query.start_after({"id": after})
        return [Entity.model_validate(s.to_dict()) for s in query.stream()]

    def atomic(
        self,
        p: Principal,
        kind: str,
        key: str,
        change: Callable[[Entity | None], Entity],
        audit: dict[str, Any],
    ) -> Entity:
        audit_entity = Entity(data=audit)
        target = f"{kind}/{key}"
        audit_key = f"audit_events/{audit_entity.id}"

        def apply(rows):
            return {target: change(rows[target]), audit_key: audit_entity}

        return self.transact(p, [target, audit_key], apply)[target]

    def transact(
        self,
        p: Principal,
        keys: builtins.list[str],
        change: Callable[[dict[str, Entity | None]], dict[str, Entity | None]],
        *,
        allow_locked: bool = False,
    ) -> dict[str, Entity]:
        keys = list(dict.fromkeys(["control/privacy", "control/runtime", *keys]))
        refs = {key: self.reference(p, key) for key in keys}

        @firestore.transactional
        def execute(transaction):
            rows = {}
            for key, ref in refs.items():
                snapshot = ref.get(transaction=transaction)
                rows[key] = (
                    Entity(id="ai_control", data=snapshot.to_dict() or {})
                    if key == "@config/ai_control" and snapshot.exists
                    else Entity.model_validate(snapshot.to_dict())
                    if snapshot.exists
                    else None
                )
            privacy = rows["control/privacy"]
            if not allow_locked and privacy and privacy.data.get("state") != "active":
                raise AccountLocked("Account is being erased")
            changes = change(rows)
            for key, entity in changes.items():
                if entity is None:
                    transaction.delete(refs[key])
                else:
                    transaction.set(refs[key], entity.model_dump(mode="json"))
            return {key: entity for key, entity in changes.items() if entity is not None}

        for attempt in range(5):
            try:
                return execute(self.client.transaction(max_attempts=1))
            except ValueError as error:
                if not isinstance(error.__cause__, Aborted):
                    raise
                if attempt == 4:
                    raise Conflict("Concurrent transaction retry budget exhausted") from None
                time.sleep(secrets.SystemRandom().uniform(0.02, min(1, 0.1 * 2**attempt)))
        raise Conflict("Concurrent transaction retry budget exhausted")

    def query(self, p: Principal, kind: str, spec: QuerySpec) -> builtins.list[Entity]:
        query = self.collection(p, kind)
        for path, operator, value in spec.filters:
            query = query.where(filter=FieldFilter(path, operator, value))
        direction = firestore.Query.DESCENDING if spec.descending else firestore.Query.ASCENDING
        query = query.order_by(spec.order, direction=direction)
        if spec.order != "id":
            query = query.order_by("id", direction=direction)
        if spec.after:
            query = query.start_after(spec.after)
        if spec.projection is not None:
            query = query.select(["id", "version", "created_at", "updated_at", *spec.projection])
        return [Entity.model_validate(row.to_dict()) for row in query.limit(spec.limit).stream()]

    def aggregate(
        self,
        p: Principal,
        kind: str,
        filters: builtins.list[tuple[str, str, Any]],
        sums: dict[str, str],
    ) -> dict[str, float]:
        query = self.collection(p, kind)
        for path, operator, value in filters:
            query = query.where(filter=FieldFilter(path, operator, value))
        aggregate = query.count(alias="count")
        for alias, path in sums.items():
            aggregate = aggregate.sum(path, alias=alias)
        return {cell.alias: cell.value for row in aggregate.get() for cell in row}

    def erase_page(self, p: Principal, limit: int = 100) -> int:
        """Delete a bounded page, including nested documents. Privacy tombstone is retained."""
        tenant = self.collection(p, "control").parent
        deleted = 0
        batch = self.client.batch()
        for collection in tenant.collections():
            if collection.id == "control":
                continue
            for document in collection.list_documents(page_size=limit - deleted):
                # Recursive deletion handles future per-record subcollections too.
                self.client.recursive_delete(document)
                deleted += 1
                if deleted >= limit:
                    return deleted
        for document in self.collection(p, "control").stream():
            if document.id != "privacy" and deleted < limit:
                batch.delete(document.reference)
                deleted += 1
        batch.commit()
        if deleted < limit:
            legacy = self.client.document(f"tenants/{p.tenant_id}")
            # Legacy LangGraph checkpoints used a root tenant collection.
            for collection in legacy.collections():
                for document in collection.list_documents(page_size=limit - deleted):
                    self.client.recursive_delete(document)
                    deleted += 1
                    if deleted >= limit:
                        return deleted
            if not deleted and legacy.get().exists:
                legacy.delete()
                deleted += 1
        return deleted
