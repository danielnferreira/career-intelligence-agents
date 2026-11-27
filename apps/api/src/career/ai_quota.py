"""Atomic per-attempt reservations shared by all worker instances and tenants."""

import hashlib

from pydantic import Field

from career.models import Entity, StrictModel, now
from career.service import DomainError, Service
from career.workflows import WorkflowControl


class CallReservation(StrictModel):
    agent_name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    idempotency_key: str = Field(min_length=1, max_length=200)
    max_tokens: int = Field(ge=1, le=100000)


def reserve_call(service: Service, run_id: str, token: str, input: CallReservation) -> Entity:
    day = now().date().isoformat()
    digest = hashlib.sha256(f"{run_id}:{input.idempotency_key}".encode()).hexdigest()
    record_key, run_key = f"llm_reservations/{digest}", f"workflow_runs/{run_id}"
    tenant_key, global_key, config_key = f"ai_quotas/{day}", f"@quota/{day}", "@config/ai_control"
    settings = service.settings

    def apply(rows):
        run, control, runtime = rows[run_key], rows[config_key], rows["control/runtime"]
        if not run:
            raise DomainError("NOT_FOUND", "Run not found")
        WorkflowControl.verify_lease(run.data, token)
        if input.max_tokens > run.data["token_budget"] - run.data.get("used_tokens", 0):
            raise DomainError("TOKEN_QUOTA", "Remaining run budget cannot cover this model attempt")
        if (
            service.kill
            or not control
            or control.data.get("paused") is not False
            or (runtime and runtime.data.get("kill_switch"))
        ):
            raise DomainError("EXECUTION_DISABLED", "AI execution is paused")
        if rows[record_key]:
            raise DomainError(
                "CALL_ALREADY_RESERVED", "This model attempt has already been reserved"
            )
        changes = {}
        for key, calls_limit, tokens_limit, cost_limit in (
            (
                tenant_key,
                settings.daily_llm_call_limit,
                settings.daily_token_limit,
                settings.daily_estimated_cost_limit_usd,
            ),
            (
                global_key,
                settings.global_daily_llm_call_limit,
                settings.global_daily_token_limit,
                settings.global_daily_estimated_cost_limit_usd,
            ),
        ):
            old = rows[key] or Entity(id=day)
            data = {
                "calls": old.data.get("calls", 0) + 1,
                "tokens_reserved": old.data.get("tokens_reserved", 0) + input.max_tokens,
                "cost_reserved_usd": old.data.get("cost_reserved_usd", 0)
                + max(
                    settings.llm_call_cost_reservation_usd,
                    input.max_tokens * settings.llm_reservation_usd_per_million_tokens / 1000000,
                ),
            }
            if (
                data["calls"] > calls_limit
                or data["tokens_reserved"] > tokens_limit
                or data["cost_reserved_usd"] > cost_limit
            ):
                raise DomainError("AI_QUOTA_EXCEEDED", "Daily AI reservation limit reached")
            changes[key] = old.model_copy(
                update={"data": data, "updated_at": now(), "version": old.version + 1}
            )
        changes[record_key] = Entity(
            id=digest,
            data={
                "run_id": run_id,
                "agent": input.agent_name,
                "max_tokens": input.max_tokens,
                "period": day,
            },
        )
        return changes

    return service.repo.transact(
        service.p, [run_key, record_key, tenant_key, global_key, config_key], apply
    )[record_key]
