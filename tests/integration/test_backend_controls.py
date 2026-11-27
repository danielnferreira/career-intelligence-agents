import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from career.domain import JobFilters, JobSort
from career.limits import consume_request
from career.models import Entity, Principal, now
from career.privacy import Privacy
from career.repository import FirestoreRepository
from career.service import DomainError, Service, search_tokens
from career.workflows import WorkflowControl

pytestmark = pytest.mark.skipif(
    os.environ.get("FIRESTORE_EMULATOR_HOST", "").split(":")[0] not in ("127.0.0.1", "localhost"),
    reason="Local Firestore emulator required; never run against real user data",
)


@pytest.fixture
def native():
    repo = FirestoreRepository("your-gcp-project-id", "(default)", "staging")
    repo.client.document("config/ai_control").set({"paused": False})
    tenant_id = "synthetic-test-" + uuid4().hex
    service = Service(
        repo, Principal(user_id="synthetic", tenant_id=tenant_id), "integration", False
    )
    yield service
    assert tenant_id.startswith("synthetic-test-")
    repo.client.recursive_delete(repo.collection(service.p, "control").parent)


def test_native_filtered_cursor_and_tenant_scope(native):
    for key, title in (("a", "Delivery Lead"), ("b", "Delivery Manager"), ("c", "Unrelated role")):
        native.save(
            "jobs",
            key,
            {
                "title": title,
                "status": "unknown",
                "work_mode": "remote",
                "search_tokens": search_tokens(title),
            },
        )
    filters = JobFilters(search="delivery", status="unknown")
    rows, cursor = native.jobs_page(1, None, filters, JobSort.TITLE)
    assert [row.id for row in rows] == ["a"]
    rows, cursor = native.jobs_page(1, cursor, filters, JobSort.TITLE)
    assert [row.id for row in rows] == ["b"] and cursor is None


def test_native_date_cursor_preserves_identical_timestamp_ties(native):
    stamp = now()
    for key in ("a", "b", "c"):
        entity = Entity(id=key, created_at=stamp, data={"title": key})
        native.repo.atomic(native.p, "jobs", key, lambda _, value=entity: value, {})
    rows, cursor = native.jobs_page(1, None, JobFilters(), JobSort.OLDEST)
    assert [row.id for row in rows] == ["a"]
    rows, cursor = native.jobs_page(1, cursor, JobFilters(), JobSort.OLDEST)
    assert [row.id for row in rows] == ["b"]
    rows, _ = native.jobs_page(1, cursor, JobFilters(), JobSort.OLDEST)
    assert [row.id for row in rows] == ["c"]


def test_native_global_quota_aggregates_and_legacy_erase(native):
    from career.ai_quota import CallReservation, reserve_call
    from career.repository import QuerySpec

    principal = native.p
    run = native.enqueue("search", "native-ai-reservation")
    token = WorkflowControl(native).claim(run.id).data["claim_token"]
    native.settings.global_daily_llm_call_limit = 2
    global_ref = native.repo.reference(principal, "@quota/" + now().date().isoformat())
    global_ref.delete()  # Emulator-only test module; never executes against a remote database.

    def reserve(index):
        try:
            reserve_call(
                native,
                run.id,
                token,
                CallReservation(agent_name="native", idempotency_key=str(index), max_tokens=10),
            )
            return True
        except DomainError as error:
            assert error.code == "AI_QUOTA_EXCEEDED"
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(4))) == 2
    assert native.repo.aggregate(
        principal, "llm_reservations", [], {"tokens": "data.max_tokens"}
    ) == {"count": 2, "tokens": 20}
    projected = native.repo.query(
        principal, "llm_reservations", QuerySpec(10, projection=["data.agent"])
    )
    assert len(projected) == 2 and projected[0].data == {"agent": "native"}
    native.repo.client.document(
        f"tenants/{principal.tenant_id}/workflow_runs/legacy/checkpoints/private"
    ).set({"synthetic": True})
    for _ in range(10):
        if not native.repo.erase_page(principal, 100):
            break
    assert (
        not native.repo.client.document(
            f"tenants/{principal.tenant_id}/workflow_runs/legacy/checkpoints/private"
        )
        .get()
        .exists
    )
    global_ref.delete()


def test_native_distributed_quota_transaction(native):
    native.settings.requests_per_minute = 2

    def attempt(_):
        try:
            consume_request(native)
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(attempt, range(4))) == 2


def test_native_only_one_worker_can_claim(native):
    run = native.enqueue("search", "native-worker-claim")
    first = WorkflowControl(native).claim(run.id)
    from career.repository import Conflict

    with pytest.raises(Conflict):
        WorkflowControl(native).claim(run.id)
    result = WorkflowControl(native).finish(run.id, first.data["claim_token"], True)
    assert result.data["state"] == "succeeded"


def test_native_erasure_includes_nested_documents(native):
    class EmptyStorage:
        def delete_prefix_page(self, prefix, limit=100):
            return 0

    native.save("jobs", "a", {"title": "Synthetic"})
    nested = (
        native.repo.collection(native.p, "jobs")
        .document("a")
        .collection("snapshots")
        .document("nested")
    )
    nested.set({"synthetic": True})
    privacy = Privacy(native, EmptyStorage())
    operation = privacy.request("erase", "native-erasure-request")
    for _ in range(10):
        state = privacy.erase_step(operation.id)
        if state.data["state"] == "erased":
            break
    assert state.data["state"] == "erased"
    assert not nested.get().exists
