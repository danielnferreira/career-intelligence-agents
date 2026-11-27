import base64
import hashlib
import json
import re
import unicodedata
from typing import Any, Literal
from urllib.parse import urlsplit

from career.config import Settings
from career.domain import JobFilters, JobSort
from career.models import ApplicationStatus, Entity, Principal, WorkerEvent, now
from career.repository import AccountLocked, Conflict, QuerySpec, Repository

MIN_RETENTION_DAYS = 30
MAX_RETENTION_DAYS = 1095


def validate_retention_days(value: Any) -> int:
    """Validate retention_days against the safe inclusive range [30, 1095]."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainError(
            "INVALID_RETENTION", "retention_days must be an integer between 30 and 1095"
        )
    if not MIN_RETENTION_DAYS <= value <= MAX_RETENTION_DAYS:
        raise DomainError("INVALID_RETENTION", "retention_days must be between 30 and 1095")
    return value


class DomainError(Exception):
    def __init__(self, code: str, message: str):
        self.code, self.message = code, message


def search_tokens(text: str) -> list[str]:
    normalized = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    return sorted(set(re.findall(r"[a-z0-9]{2,40}", normalized)))[:128]


def validate_url(url: str) -> str:
    parsed = urlsplit(url)
    # Only enqueue HTTPS DNS names; worker MUST resolve/filter IPs on every redirect.
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise DomainError("INVALID_URL", "Public HTTPS URL required")
    if not re.fullmatch(
        r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,63}", host
    ) or host.endswith((".local", ".internal", ".localhost")):
        raise DomainError("INVALID_URL", "Public DNS hostname required")
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        raise DomainError("SOURCE_EXCLUDED", "LinkedIn is excluded")
    return url


class Service:
    def __init__(
        self, repo: Repository, principal: Principal, correlation: str, kill: bool, publisher=None
    ):
        self.repo, self.p, self.correlation, self.kill = repo, principal, correlation, kill
        self.settings = Settings()
        self.publisher = publisher

    def schedule(self, row: Entity, purpose: str = "workflow"):
        if self.publisher:
            try:
                self.publisher(self, row.id, purpose)
            except Exception:
                from career.telemetry import logger

                logger.info(
                    {"event": "outbox_dispatch_deferred", "correlation_id": self.correlation}
                )

    def ensure_active(self):
        privacy = self.repo.get(self.p, "control", "privacy")
        if privacy and privacy.data.get("state") != "active":
            raise AccountLocked("Account is being erased")

    def execution_disabled(self) -> bool:
        policy = self.repo.get(self.p, "control", "runtime")
        return self.kill or self.repo.ai_paused() or bool(policy and policy.data.get("kill_switch"))

    def begin_upload(self) -> str:
        from datetime import timedelta

        from career.models import new_id

        token = new_id()
        key = "control/uploads"

        def apply(rows):
            old = rows[key] or Entity(id="uploads", data={})
            leases = {k: v for k, v in old.data.items() if v > now().isoformat()}
            if len(leases) >= 3:
                raise DomainError("CONCURRENCY_LIMIT", "Upload concurrency limit reached")
            leases[token] = (now() + timedelta(minutes=5)).isoformat()
            return {key: old.model_copy(update={"data": leases, "updated_at": now()})}

        self.repo.transact(self.p, [key], apply)
        return token

    def end_upload(self, token: str):
        key = "control/uploads"

        def apply(rows):
            old = rows[key]
            if not old:
                return {}
            data = dict(old.data)
            data.pop(token, None)
            return {key: old.model_copy(update={"data": data, "updated_at": now()})}

        self.repo.transact(self.p, [key], apply, allow_locked=True)

    def request_resume(
        self, job_id: str, idempotency_key: str, template_id: str | None = None
    ) -> Entity:
        from career.domain import JobSnapshotData, Provenance

        job = self.get("jobs", job_id)
        profile = self.get("profiles", "current")
        if not job or not profile:
            raise DomainError("PROFILE_OR_JOB_REQUIRED", "Profile and job are required")
        templates = (
            [self.get("resume_templates", template_id)]
            if template_id
            else self.repo.list(self.p, "resume_templates", "", 100)
        )
        preferred = "PT" if profile.data.get("locale") == "pt-BR" else "EN"
        template = next(
            (t for t in templates if t and (template_id or t.data["language"] == preferred)), None
        )
        if not template:
            raise DomainError("TEMPLATE_REQUIRED", "Upload and select a base resume")
        snapshot_id = hashlib.sha256(f"{job_id}:{job.version}".encode()).hexdigest()
        snapshot = JobSnapshotData(
            job_id=job_id,
            job_version=job.version,
            description=job.data["description"],
            content_hash=job.data["content_hash"],
            provenance=Provenance(source=job.data["source"], content_hash=job.data["content_hash"]),
        )
        self.create_immutable("job_snapshots", snapshot_id, snapshot.model_dump(mode="json"))
        self.create_immutable("profile_versions", str(profile.version), profile.data)
        return self.enqueue(
            "resume",
            idempotency_key,
            {
                "job_snapshot_id": snapshot_id,
                "template_id": template.id,
                "language": template.data["language"],
            },
            job_id,
        )

    def create_immutable(self, kind: str, key: str, data: dict) -> Entity:
        def create(old):
            if old:
                if old.data != data:
                    raise Conflict("Immutable version already exists with different content")
                return old
            return Entity(id=key, data=data)

        return self.repo.atomic(
            self.p, kind, key, create, self.audit("create_immutable", kind, key)
        )

    def publish_scoped(
        self, run_id: str, token: str, kind: str, key: str, data: dict, *, mutable_job: bool = False
    ) -> Entity:
        from career.workflows import WorkflowControl

        self.get(kind, key)
        target, run_key = f"{kind}/{key}", f"workflow_runs/{run_id}"
        audit = Entity(data=self.audit("worker_publish", kind, key))
        audit_key = f"audit_events/{audit.id}"

        def apply(rows):
            run = rows[run_key]
            if not run:
                raise DomainError("NOT_FOUND", "Run not found")
            WorkflowControl.verify_lease(run.data, token)
            runtime = rows["control/runtime"]
            global_control = rows["@config/ai_control"]
            if (
                self.kill
                or not global_control
                or global_control.data.get("paused") is not False
                or bool(runtime and runtime.data.get("kill_switch"))
            ):
                raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
            old = rows[target]
            if mutable_job and kind == "jobs":
                updated = dict(data)
                if old and old.data.get("content_hash") == data.get("content_hash"):
                    updated.update(
                        {
                            name: old.data.get(name)
                            for name in ("assessment_id", "fit_score", "assessment_profile_version")
                        }
                    )
                return {
                    target: Entity(
                        id=key,
                        created_at=old.created_at if old else now(),
                        version=old.version + 1 if old else 1,
                        data=updated,
                    ),
                    audit_key: audit,
                }
            if old:
                if old.data != data:
                    raise Conflict("Immutable result already exists")
                return {target: old}
            return {target: Entity(id=key, data=data), audit_key: audit}

        return self.repo.transact(
            self.p, [target, run_key, audit_key, "@config/ai_control"], apply
        )[target]

    def get(self, kind: str, key: str) -> Entity | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
            raise DomainError("INVALID_ID", "Invalid resource identifier")
        self.ensure_active()
        return self.repo.get(self.p, kind, key)

    def page(self, kind: str, first: int, after: str | None) -> tuple[list[Entity], str | None]:
        self.ensure_active()
        if not 1 <= first <= 100:
            raise DomainError("INVALID_PAGE", "first must be between 1 and 100")
        cursor = ""
        if after:
            try:
                cursor = base64.b64decode(after, validate=True).decode()
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", cursor):
                    raise ValueError
            except (ValueError, UnicodeError):
                raise DomainError("INVALID_CURSOR", "Invalid cursor") from None
        items = self.repo.list(self.p, kind, cursor, first + 1)
        following = (
            base64.b64encode(items[first - 1].id.encode()).decode() if len(items) > first else None
        )
        return items[:first], following

    def jobs_page(
        self, first: int, after: str | None, filters: JobFilters, sort: JobSort
    ) -> tuple[list[Entity], str | None]:
        self.ensure_active()
        if not 1 <= first <= 100:
            raise DomainError("INVALID_PAGE", "first must be between 1 and 100")
        binding = hashlib.sha256(
            json.dumps(
                [self.p.tenant_id, filters.model_dump(mode="json"), sort.value], sort_keys=True
            ).encode()
        ).hexdigest()
        cursor = None
        if after:
            try:
                if len(after) > 4096:
                    raise ValueError
                data = json.loads(base64.b64decode(after, validate=True))
                if data["binding"] != binding or not isinstance(data["values"], dict):
                    raise ValueError
                cursor = data["values"]
                expected_keys = {sort.value.lstrip("-"), "id"}
                if set(cursor) != expected_keys or not all(
                    isinstance(v, str) for v in cursor.values()
                ):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                raise DomainError(
                    "INVALID_CURSOR", "Cursor does not match the current query"
                ) from None
        conditions = []
        for key, value in filters.model_dump(mode="json", exclude_none=True).items():
            if key != "search":
                conditions.append((f"data.{key}", "==", value))
        if filters.search:
            terms = search_tokens(filters.search)
            if not terms or len(terms) > 10:
                raise DomainError("INVALID_SEARCH", "Search requires 1-10 words")
            conditions.append(("data.search_tokens", "array_contains_any", terms))
        order = sort.value.lstrip("-")
        rows = self.repo.query(
            self.p,
            "jobs",
            QuerySpec(first + 1, conditions, order, sort.value.startswith("-"), cursor),
        )
        following = None
        if len(rows) > first:
            last = rows[first - 1]
            values = {"id": last.id}
            if order != "id":
                values[order] = (
                    last.data["title"]
                    if order == "data.title"
                    else last.model_dump(mode="json")[order]
                )
            following = base64.b64encode(
                json.dumps({"binding": binding, "values": values}, sort_keys=True).encode()
            ).decode()
        return rows[:first], following

    def update_profile(self, data: dict, expected: int) -> Entity:
        from career.domain import TenantData, UserData

        key = "profiles/current"
        version_key = f"profile_versions/{expected + 1}"
        audit = Entity(data=self.audit("update", "profiles", "current"))
        audit_key = f"audit_events/{audit.id}"

        def change(rows):
            old = rows[key]
            if (old.version if old else 0) != expected or rows[version_key] is not None:
                raise Conflict("Profile version changed")
            profile = Entity(
                id="current",
                version=expected + 1,
                created_at=old.created_at if old else now(),
                data=data,
            )
            user = rows["users/current"]
            user_data = UserData(
                locale=data.get("locale", "pt-BR"),
                consent_version=data["consent_version"],
                consent_at=user.data["consent_at"]
                if user and user.data["consent_version"] == data["consent_version"]
                else now(),
            ).model_dump(mode="json")
            return {
                key: profile,
                version_key: profile.model_copy(update={"id": str(expected + 1)}),
                audit_key: audit,
                "users/current": Entity(
                    id="current",
                    version=user.version + 1 if user else 1,
                    created_at=user.created_at if user else now(),
                    data=user_data,
                ),
                "tenants/settings": rows["tenants/settings"]
                or Entity(
                    id="settings", data=TenantData(owner_id=self.p.user_id).model_dump(mode="json")
                ),
            }

        return self.repo.transact(
            self.p, [key, version_key, audit_key, "users/current", "tenants/settings"], change
        )[key]

    def update_preferences(self, data: dict, expected: int) -> Entity:
        """Persist SearchPreferences and transactionally sync tenants/settings.retention_days."""
        from career.domain import TenantData

        retention_days = validate_retention_days(data.get("retention_days", 180))
        prefs_key = "search_preferences/current"
        tenant_key = "tenants/settings"
        audit = Entity(data=self.audit("update", "search_preferences", "current"))
        audit_key = f"audit_events/{audit.id}"

        def change(rows):
            old_prefs = rows[prefs_key]
            if (old_prefs.version if old_prefs else 0) != expected:
                raise Conflict("Resource version changed")
            updated_prefs = Entity(
                id="current",
                version=old_prefs.version + 1 if old_prefs else 1,
                created_at=old_prefs.created_at if old_prefs else now(),
                data={**data, "retention_days": retention_days},
            )
            old_tenant = rows[tenant_key]
            if old_tenant is None:
                tenant_data = TenantData(
                    owner_id=self.p.user_id, retention_days=retention_days
                ).model_dump(mode="json")
                updated_tenant = Entity(id="settings", data=tenant_data)
            else:
                tenant_data = {**old_tenant.data, "retention_days": retention_days}
                updated_tenant = Entity(
                    id="settings",
                    version=old_tenant.version + 1,
                    created_at=old_tenant.created_at,
                    data=tenant_data,
                )
            return {prefs_key: updated_prefs, tenant_key: updated_tenant, audit_key: audit}

        return self.repo.transact(self.p, [prefs_key, tenant_key, audit_key], change)[prefs_key]

    def update_tenant_settings(self, data: dict, expected: int) -> Entity:
        """Persist tenants/settings and transactionally sync search_preferences.retention_days."""
        retention_days = validate_retention_days(data.get("retention_days", 180))
        prefs_key = "search_preferences/current"
        tenant_key = "tenants/settings"
        audit = Entity(data=self.audit("update", "tenants", "settings"))
        audit_key = f"audit_events/{audit.id}"

        def change(rows):
            old_tenant = rows[tenant_key]
            if (old_tenant.version if old_tenant else 0) != expected:
                raise Conflict("Resource version changed")
            updated_tenant = Entity(
                id="settings",
                version=old_tenant.version + 1 if old_tenant else 1,
                created_at=old_tenant.created_at if old_tenant else now(),
                data={**data, "retention_days": retention_days},
            )
            writes = {tenant_key: updated_tenant, audit_key: audit}
            old_prefs = rows[prefs_key]
            if old_prefs is not None and old_prefs.data.get("retention_days") != retention_days:
                writes[prefs_key] = Entity(
                    id="current",
                    version=old_prefs.version + 1,
                    created_at=old_prefs.created_at,
                    data={**old_prefs.data, "retention_days": retention_days},
                )
            return writes

        return self.repo.transact(self.p, [prefs_key, tenant_key, audit_key], change)[tenant_key]

    def save(self, kind: str, key: str, data: dict, expected: int | None = None) -> Entity:
        def change(old):
            if expected is not None and (old.version if old else 0) != expected:
                raise Conflict("Resource version changed")
            return Entity(
                id=key,
                version=old.version + 1 if old else 1,
                created_at=old.created_at if old else now(),
                data=data,
            )

        return self.repo.atomic(self.p, kind, key, change, self.audit("save", kind, key))

    def audit(self, operation: str, kind: str, key: str) -> dict[str, Any]:
        return {
            "actor": self.p.user_id,
            "operation": operation,
            "resource_type": kind,
            "resource_id": key,
            "correlation_id": self.correlation,
        }

    def enqueue(
        self,
        operation: Literal["search", "import_url", "match", "resume", "delete_data"],
        key: str,
        payload: dict | None = None,
        job_id: str | None = None,
    ) -> Entity:
        if self.execution_disabled():
            raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", key):
            raise DomainError("INVALID_KEY", "Idempotency key must contain 8-128 safe characters")
        if job_id and not self.get("jobs", job_id):
            raise DomainError("NOT_FOUND", "Job not found")
        profile = self.get("profiles", "current")
        if operation in ("match", "resume") and profile is None:
            raise DomainError("PROFILE_REQUIRED", "Create a profile before requesting analysis")
        if operation == "search" and payload is None:
            from career.models import Preferences

            preferences = self.get("search_preferences", "current")
            payload = {
                "preferences": Preferences.model_validate(preferences.data).model_dump()
                if preferences
                else Preferences().model_dump()
            }
        if operation == "match" and job_id and profile:
            from career.domain import JobSnapshotData, Provenance

            job = self.get("jobs", job_id)
            if job is None:
                raise DomainError("NOT_FOUND", "Job not found")
            snapshot_id = hashlib.sha256(f"{job_id}:{job.version}".encode()).hexdigest()
            snapshot = JobSnapshotData(
                job_id=job_id,
                job_version=job.version,
                description=job.data["description"],
                content_hash=job.data["content_hash"],
                provenance=Provenance(
                    source=job.data["source"], content_hash=job.data["content_hash"]
                ),
            )
            self.create_immutable("job_snapshots", snapshot_id, snapshot.model_dump(mode="json"))
            self.create_immutable("profile_versions", str(profile.version), profile.data)
            payload = {"job_snapshot_id": snapshot_id}
        fingerprint = hashlib.sha256(
            json.dumps([operation, payload, job_id], sort_keys=True).encode()
        ).hexdigest()
        run_id = hashlib.sha256(key.encode()).hexdigest()
        event = WorkerEvent(
            tenant_id=self.p.tenant_id,
            user_id=self.p.user_id,
            run_id=run_id,
            operation=operation,
            correlation_id=self.correlation,
            idempotency_key=key,
            payload=payload or {},
            job_id=job_id,
            profile_version=profile.version if profile else None,
        )

        quota_key = "control/quota"
        run_key = f"workflow_runs/{run_id}"
        audit = Entity(data=self.audit("enqueue", "workflow_runs", run_id))
        audit_key = f"audit_events/{audit.id}"

        def create(rows):
            runtime = rows["control/runtime"]
            if self.kill or bool(runtime and runtime.data.get("kill_switch")):
                raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
            old = rows[run_key]
            if old:
                if old.data["fingerprint"] != fingerprint:
                    raise Conflict("Idempotency key already used with another request")
                return {run_key: old}
            quota = rows[quota_key] or Entity(id="quota", data={})
            pending = dict(quota.data.get("pending", {}))
            if len(pending) >= self.settings.max_pending_runs:
                raise DomainError("QUOTA_EXCEEDED", "Pending operation quota reached")
            pending[run_id] = now().isoformat()
            quota = quota.model_copy(
                update={
                    "data": {**quota.data, "pending": pending},
                    "version": quota.version + 1,
                    "updated_at": now(),
                }
            )
            # This document is the durable outbox; no remote dispatch within the transaction.
            run = Entity(
                id=run_id,
                data={
                    "state": "queued",
                    "attempts": 0,
                    "fingerprint": fingerprint,
                    "event": event.model_dump(mode="json"),
                },
            )
            return {run_key: run, quota_key: quota, audit_key: audit}

        row = self.repo.transact(self.p, [run_key, quota_key, audit_key], create)[run_key]
        self.schedule(row)
        return row

    def run_action(self, run_id: str, action: str, expected: int) -> Entity:
        run_key, quota_key = f"workflow_runs/{run_id}", "control/quota"
        audit = Entity(data=self.audit(action, "workflow_runs", run_id))
        audit_key = f"audit_events/{audit.id}"

        def change(rows):
            old = rows[run_key]
            if old is None:
                raise DomainError("NOT_FOUND", "Run not found")
            if old.version != expected:
                raise Conflict("Resource version changed")
            state = old.data["state"]
            data = dict(old.data)
            quota = rows[quota_key] or Entity(id="quota", data={})
            qdata = dict(quota.data)
            pending = dict(qdata.get("pending", {}))
            leases = dict(qdata.get("leases", {}))
            if action == "cancel" and state in ("queued", "running", "cancel_requested"):
                expired = data.get("lease_expires_at", "") <= now().isoformat()
                data["state"] = "cancelled" if state == "queued" or expired else "cancel_requested"
                if data["state"] == "cancelled":
                    pending.pop(run_id, None)
                    leases.pop(run_id, None)
            elif (
                action == "retry"
                and state == "failed"
                and data["attempts"] < 3
                and not self.execution_disabled()
            ):
                if len(pending) >= self.settings.max_pending_runs:
                    raise DomainError("QUOTA_EXCEEDED", "Pending operation quota reached")
                pending[run_id] = now().isoformat()
                data["state"] = "queued"
            else:
                raise DomainError("INVALID_TRANSITION", "Run cannot transition")
            return {
                run_key: old.model_copy(
                    update={"data": data, "version": old.version + 1, "updated_at": now()}
                ),
                quota_key: quota.model_copy(
                    update={
                        "data": {**qdata, "pending": pending, "leases": leases},
                        "updated_at": now(),
                    }
                ),
                audit_key: audit,
            }

        self.get("workflow_runs", run_id)  # validate ID before addressing Firestore
        row = self.repo.transact(self.p, [run_key, quota_key, audit_key], change)[run_key]
        if row.data["state"] == "queued":
            self.schedule(row)
        return row

    def application_status(
        self, job_id: str, status: ApplicationStatus, confirmed: bool, expected: int
    ) -> Entity:
        if not self.get("jobs", job_id):
            raise DomainError("NOT_FOUND", "Job not found")
        if status == ApplicationStatus.SENT:
            raise DomainError(
                "MANUAL_CONFIRMATION_REQUIRED",
                "Confirm submission through confirmManualApplication",
            )
        return self.save(
            "applications",
            job_id,
            {
                "job_id": job_id,
                "status": status.value,
                "manually_confirmed": confirmed if status == ApplicationStatus.SENT else False,
            },
            expected,
        )
