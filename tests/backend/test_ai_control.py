from concurrent.futures import ThreadPoolExecutor

import pytest
from career.ai_quota import CallReservation, reserve_call
from career.checkpoints import CheckpointInput, load_checkpoint, save_checkpoint
from career.models import Entity, Principal
from career.service import DomainError, Service
from career.workflows import WorkflowControl
from conftest import MemoryStorage


def claim(service):
    run = service.enqueue("search", "quota-test-key")
    return run.id, WorkflowControl(service).claim(run.id).data["claim_token"]


def test_global_quota_is_atomic_across_tenants(service):
    service.settings.global_daily_llm_call_limit = 3
    run_id, token = claim(service)
    other = Service(service.repo, Principal(user_id="other", tenant_id="other"), "test", False)
    other.settings.global_daily_llm_call_limit = 3
    other_run, other_token = claim(other)

    def attempt(index):
        current, run, lease = (
            (service, run_id, token) if index % 2 else (other, other_run, other_token)
        )
        try:
            reserve_call(
                current,
                run,
                lease,
                CallReservation(agent_name="test", idempotency_key=str(index), max_tokens=10),
            )
            return True
        except DomainError as error:
            assert error.code == "AI_QUOTA_EXCEEDED"
            return False

    with ThreadPoolExecutor(max_workers=10) as pool:
        assert sum(pool.map(attempt, range(10))) == 3


def test_reservation_replay_and_global_pause_fail_closed(service):
    run_id, token = claim(service)
    request = CallReservation(agent_name="test", idempotency_key="attempt-one", max_tokens=10)
    reserve_call(service, run_id, token, request)
    with pytest.raises(DomainError, match="already"):
        reserve_call(service, run_id, token, request)
    service.repo.items[("@global", "@config", "ai_control")] = Entity(
        id="ai_control", data={"paused": True}
    )
    assert service.execution_disabled()
    with pytest.raises(DomainError, match="paused"):
        reserve_call(service, run_id, token, request)


def test_checkpoint_roundtrip_scope_cancel_and_erasure(service):
    objects = MemoryStorage()
    run_id, token = claim(service)
    state = {
        "tenant_id": service.p.tenant_id,
        "run_id": run_id,
        "correlation_id": "test",
        "private": "synthetic",
    }
    saved = save_checkpoint(
        service, objects, run_id, token, CheckpointInput(node_name="supervisor", state=state)
    )
    assert load_checkpoint(service, objects, run_id, token)["state"] == state
    with pytest.raises(DomainError, match="scope"):
        save_checkpoint(
            service,
            objects,
            run_id,
            token,
            CheckpointInput(node_name="test", state={**state, "tenant_id": "other"}),
        )
    current = service.get("workflow_runs", run_id)
    service.run_action(run_id, "cancel", current.version)
    with pytest.raises(DomainError, match="lease"):
        load_checkpoint(service, objects, run_id, token)
    from career.privacy import Privacy

    operation = Privacy(service, objects).request("erase", "erase-private-checkpoint")
    for _ in range(10):
        if Privacy(service, objects).erase_step(operation.id).data["state"] == "erased":
            break
    assert not objects.objects
    assert service.repo.get(service.p, "checkpoints", saved["id"]) is None
