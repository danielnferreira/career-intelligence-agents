"""Bounded operator job for durable export/erase. Run with a dedicated API job identity."""

import hashlib
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/src"))
from career.config import Settings
from career.models import Principal
from career.privacy import Privacy
from career.repository import FirestoreRepository
from career.service import Service
from career.storage import GCSStorage

settings = Settings()
uid = os.environ["AV_PRIVACY_USER_ID"]
operation_id = os.environ["AV_PRIVACY_OPERATION_ID"]
if not re.fullmatch(r"[a-f0-9]{64}", operation_id):
    raise ValueError("Invalid operation identifier")
principal = Principal(user_id=uid, tenant_id=hashlib.sha256(uid.encode()).hexdigest())
repo = FirestoreRepository(settings.project_id, settings.firestore_database, settings.namespace)
privacy = Privacy(
    Service(repo, principal, "privacy-job", settings.kill_switch),
    GCSStorage(settings.project_id, settings.storage_bucket),
)
control = repo.get(principal, "control", "privacy")
erasing = control and control.data.get("operation_id") == operation_id
deadline = time.monotonic() + 45
while time.monotonic() < deadline:
    result = privacy.erase_step(operation_id) if erasing else privacy.export_step(operation_id)
    state = result.data["state"]
    if state in ("completed", "erased"):
        if erasing:
            from career.auth import firebase_app
            from firebase_admin import auth

            try:
                auth.delete_user(uid, app=firebase_app())
            except auth.UserNotFoundError:
                pass
            target = "control/privacy"

            def mark_identity(rows, target=target):
                old = rows[target]
                if old is None:
                    raise ValueError("Erasure tombstone is missing")
                return {
                    target: old.model_copy(update={"data": {**old.data, "identity_erased": True}})
                }

            repo.transact(principal, [target], mark_identity, allow_locked=True)
        print(f"Privacy operation {state}; scope: API namespace")
        break
else:
    print("Privacy operation checkpoint saved; invoke the job again to continue")
    sys.exit(3)
