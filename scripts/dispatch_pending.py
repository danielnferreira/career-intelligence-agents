"""Scoped outbox recovery for the API operator. Uses ADC, never key files."""

import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/src"))
from career.config import Settings
from career.dispatch import dispatch
from career.models import Principal
from career.repository import FirestoreRepository
from career.service import Service

settings = Settings()
uid = os.environ["AV_DISPATCH_USER_ID"]
principal = Principal(user_id=uid, tenant_id=hashlib.sha256(uid.encode()).hexdigest())
repo = FirestoreRepository(settings.project_id, settings.firestore_database, settings.namespace)
service = Service(repo, principal, "outbox-recovery", settings.kill_switch)
count = 0
for kind, purpose in (("workflow_runs", "workflow"), ("privacy_runs", "privacy")):
    for row in repo.list(principal, kind, "", 100):
        if row.data.get("state") == "queued":
            dispatch(service, row.id, row.data["kind"] if purpose == "privacy" else purpose)
            count += 1
print(f"Dispatched {count} pending operations")
