import os
from uuid import uuid4

import pytest
from career.models import Principal
from career.repository import Conflict, FirestoreRepository
from career.service import Service

pytestmark = pytest.mark.skipif(
    os.environ.get("FIRESTORE_EMULATOR_HOST", "").split(":")[0] not in ("127.0.0.1", "localhost"),
    reason="Local Firestore emulator required; never run against real user data",
)


def test_transactions_isolation_outbox_and_audit():
    repo = FirestoreRepository("your-gcp-project-id", "(default)", "staging")
    repo.client.document("config/ai_control").set({"paused": False})
    tenant = "synthetic-test-" + uuid4().hex
    principal = Principal(user_id="synthetic", tenant_id=tenant)
    service = Service(repo, principal, "integration", False)
    other = Service(repo, Principal(user_id="other", tenant_id=tenant + "-other"), "test", False)
    try:
        first = service.save("profiles", "current", {"summary": "Synthetic data only"}, 0)
        assert first.version == 1
        with pytest.raises(Conflict):
            service.save("profiles", "current", {}, 0)
        assert other.get("profiles", "current") is None
        run = service.enqueue("search", "synthetic-integration-key")
        assert service.enqueue("search", "synthetic-integration-key").id == run.id
        assert repo.list(principal, "audit_events", "", 100)
    finally:
        for kind in ("profiles", "workflow_runs", "audit_events"):
            for document in repo.collection(principal, kind).stream():
                document.reference.delete()
