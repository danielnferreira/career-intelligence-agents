"""Durable API-owned leases, quotas and result ingestion; agent orchestration is external."""

import hashlib
from datetime import timedelta

from career.domain import UsageEventData
from career.models import Entity, new_id, now
from career.repository import Conflict
from career.service import DomainError, Service


class WorkflowControl:
    def __init__(self, service: Service):
        self.s = service

    def transition(self, run_id: str, callback, require_enabled: bool = False):
        self.s.get("workflow_runs", run_id)
        run_key, quota_key = f"workflow_runs/{run_id}", "control/quota"
        audit = Entity(data=self.s.audit("worker_transition", "workflow_runs", run_id))
        audit_key = f"audit_events/{audit.id}"

        def apply(rows):
            runtime = rows["control/runtime"]
            if require_enabled and (
                self.s.kill or bool(runtime and runtime.data.get("kill_switch"))
            ):
                raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
            run, quota = rows[run_key], rows[quota_key] or Entity(id="quota", data={})
            if not run:
                raise DomainError("NOT_FOUND", "Run not found")
            data = dict(run.data)
            quota_data = dict(quota.data)
            callback(data, quota_data)
            return {
                run_key: run.model_copy(
                    update={"data": data, "version": run.version + 1, "updated_at": now()}
                ),
                quota_key: quota.model_copy(
                    update={"data": quota_data, "version": quota.version + 1, "updated_at": now()}
                ),
                audit_key: audit,
            }

        return self.s.repo.transact(self.s.p, [run_key, quota_key, audit_key], apply)[run_key]

    def claim(self, run_id: str) -> Entity:
        token = new_id()

        def apply(run, quota):
            if self.s.execution_disabled():
                raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
            stamp = now()
            state = run["state"]
            if state == "running" and run.get("lease_expires_at", "") > stamp.isoformat():
                raise Conflict("Run already leased")
            if state not in ("queued", "running"):
                raise DomainError("INVALID_TRANSITION", "Run cannot be claimed")
            if run.get("retry_after", "") > stamp.isoformat():
                raise DomainError("BACKOFF", "Retry backoff has not elapsed")
            if run["attempts"] >= 3:
                run["state"] = "dead_letter"
                pending = dict(quota.get("pending", {}))
                pending.pop(run_id, None)
                quota["pending"] = pending
                return
            leases = {
                key: value
                for key, value in quota.get("leases", {}).items()
                if value["expires_at"] > stamp.isoformat() and key != run_id
            }
            if len(leases) >= self.s.settings.max_concurrent_runs:
                raise DomainError("CONCURRENCY_LIMIT", "Tenant concurrent execution limit reached")
            period = stamp.date().isoformat()
            if quota.get("period") != period:
                quota.update(period=period, tokens=0, estimated_cost_usd=0)
            # Expired reservations remain charged. A lost worker may have consumed tokens.
            reservation = self.s.settings.max_tokens_per_run
            if quota.get("tokens", 0) + reservation > self.s.settings.daily_token_limit:
                raise DomainError("TOKEN_QUOTA", "Daily token quota reached")
            if quota.get("estimated_cost_usd", 0) >= self.s.settings.daily_estimated_cost_limit_usd:
                raise DomainError("COST_QUOTA", "Estimated cost threshold reached")
            expires = (stamp + timedelta(seconds=self.s.settings.lease_seconds)).isoformat()
            run.update(
                state="running",
                attempts=run["attempts"] + 1,
                lease_token=hashlib.sha256(token.encode()).hexdigest(),
                lease_expires_at=expires,
                token_budget=reservation,
                used_tokens=0,
                reserved_period=period,
            )
            leases[run_id] = {"expires_at": expires}
            quota.update(leases=leases, tokens=quota.get("tokens", 0) + reservation)

        claimed = self.transition(run_id, apply, require_enabled=True)
        # claim_token is delivered only to the authenticated scoped worker, not user polling.
        return claimed.model_copy(update={"data": {**claimed.data, "claim_token": token}})

    @staticmethod
    def verify_lease(data: dict, token: str):
        if (
            data.get("state") != "running"
            or data.get("lease_token") != hashlib.sha256(token.encode()).hexdigest()
            or data.get("lease_expires_at", "") <= now().isoformat()
        ):
            raise DomainError("STALE_LEASE", "Worker lease is no longer valid")

    def heartbeat(self, run_id: str, token: str) -> Entity:
        def apply(run, quota):
            self.verify_lease(run, token)
            if self.s.execution_disabled():
                raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
            expiry = (now() + timedelta(seconds=self.s.settings.lease_seconds)).isoformat()
            run["lease_expires_at"] = expiry
            quota["leases"] = {**quota.get("leases", {}), run_id: {"expires_at": expiry}}

        return self.transition(run_id, apply, require_enabled=True)

    def finish(
        self, run_id: str, token: str, success: bool, error_code: str | None = None
    ) -> Entity:
        def apply(run, quota):
            # Cancellation can only become acknowledged cancellation, never success.
            cancelled = run["state"] == "cancel_requested"
            self.verify_lease({**run, "state": "running"} if cancelled else run, token)
            if (
                success
                and not cancelled
                and run["event"]["operation"] == "resume"
                and not run.get("result_version_ids")
            ):
                raise DomainError(
                    "RESULT_REQUIRED", "A validated resume must be published before completion"
                )
            state = (
                "cancelled"
                if cancelled
                else "succeeded"
                if success
                else "dead_letter"
                if run["attempts"] >= 3
                else "failed"
            )
            run.update(state=state, last_error_code=error_code, completed_at=now().isoformat())
            run.pop("claim_token", None)
            pending = dict(quota.get("pending", {}))
            pending.pop(run_id, None)
            leases = dict(quota.get("leases", {}))
            leases.pop(run_id, None)
            # Refund unused reservation on clean completion; crashed workers keep reservations charged.
            reserved = int(run.get("token_budget") or 0)
            used = int(run.get("used_tokens") or 0)
            unused = max(0, reserved - used)
            tokens_used_today = int(quota.get("tokens", 0))
            if run.get("reserved_period") == quota.get("period") and unused > 0:
                tokens_used_today = max(0, tokens_used_today - unused)
            quota.update(pending=pending, leases=leases, tokens=tokens_used_today)
            if not success:
                run["retry_after"] = (
                    now() + timedelta(seconds=min(300, 2 ** run["attempts"]))
                ).isoformat()

        return self.transition(run_id, apply)

    def record_usage(self, run_id: str, token: str, event_id: str, usage: UsageEventData) -> Entity:
        self.s.get("workflow_runs", run_id)
        if usage.run_id != run_id:
            raise DomainError("INVALID_RESULT", "Usage does not belong to this run")
        if usage.billed_cost_usd is not None:
            raise DomainError(
                "BILLING_SYNC_REQUIRED", "Only a billing reconciliation may report invoiced costs"
            )
        event_key, run_key, quota_key = (
            f"usage_events/{event_id}",
            f"workflow_runs/{run_id}",
            "control/quota",
        )
        digest = usage.model_dump(mode="json")

        def apply(rows):
            old, run = rows[event_key], rows[run_key]
            if old:
                if old.data != digest:
                    raise Conflict("Usage event ID reused")
                return {event_key: old}
            if not run:
                raise DomainError("NOT_FOUND", "Run not found")
            self.verify_lease(run.data, token)
            used = run.data.get("used_tokens", 0) + usage.input_tokens + usage.output_tokens
            if used > run.data["token_budget"]:
                raise DomainError("TOKEN_QUOTA", "Run token reservation exceeded")
            quota = rows[quota_key] or Entity(id="quota", data={})
            cost = quota.data.get("estimated_cost_usd", 0) + (usage.estimated_cost_usd or 0)
            return {
                event_key: Entity(id=event_id, data=digest),
                run_key: run.model_copy(
                    update={
                        "data": {**run.data, "used_tokens": used},
                        "version": run.version + 1,
                        "updated_at": now(),
                    }
                ),
                quota_key: quota.model_copy(
                    update={"data": {**quota.data, "estimated_cost_usd": cost}, "updated_at": now()}
                ),
            }

        return self.s.repo.transact(self.s.p, [event_key, run_key, quota_key], apply)[event_key]
