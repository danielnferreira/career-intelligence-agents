from datetime import timedelta
from typing import Any

from career.domain import TenantData
from career.models import Entity, now
from career.repository import QuerySpec
from career.service import MAX_RETENTION_DAYS, MIN_RETENTION_DAYS, Service

RETENTION_COLLECTIONS = ("usage_events", "agent_runs", "audit_events")


def retention_step(service: Service, collection: str) -> dict:
    """Bounded policy cleanup of activity records; originals and resume history are preserved."""
    if collection not in RETENTION_COLLECTIONS:
        raise ValueError("Collection is outside retention policy")
    settings = service.get("tenants", "settings")
    if settings is None:
        days = 365
    else:
        raw_days = settings.data.get("retention_days")
        if (
            isinstance(raw_days, bool)
            or not isinstance(raw_days, int)
            or not MIN_RETENTION_DAYS <= raw_days <= MAX_RETENTION_DAYS
        ):
            # Fail-safe no-op: never purge on invalid or corrupted retention_days.
            return {
                "collection": collection,
                "retention_days": None,
                "deleted": 0,
                "examined": 0,
            }
        days = TenantData.model_validate(settings.data).retention_days
    cutoff = now() - timedelta(days=days)
    filters: list[tuple[str, str, Any]] = [
        ("created_at", "<=", cutoff.isoformat().replace("+00:00", "Z"))
    ]
    if collection == "agent_runs":
        filters.append(("data.state", "in", ["succeeded", "failed", "cancelled"]))
    rows = service.repo.query(
        service.p,
        collection,
        QuerySpec(20, filters, "created_at"),
    )
    keys = [f"{collection}/{row.id}" for row in rows]
    count = [0]

    def remove(current):
        changes: dict[str, Entity | None] = {}
        for key in keys:
            record = current[key]
            if (
                record
                and record.created_at <= cutoff
                and (
                    collection != "agent_runs"
                    or record.data.get("state") in ("succeeded", "failed", "cancelled")
                )
            ):
                changes[key] = None
        count[0] = len(changes)
        return changes

    if keys:
        service.repo.transact(service.p, keys, remove)
    return {
        "collection": collection,
        "retention_days": days,
        "deleted": count[0],
        "examined": len(rows),
    }
