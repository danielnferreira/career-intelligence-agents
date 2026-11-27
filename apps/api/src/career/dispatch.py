"""Idempotent Cloud Tasks transport; no agent/model execution in the API process."""

import hashlib
import json
from datetime import datetime, timedelta

from google.api_core.exceptions import AlreadyExists
from google.cloud import tasks_v2

from career.models import now
from career.service import DomainError, Service, validate_url
from career.worker_auth import sign_scope


def dispatch(service: Service, resource_id: str, purpose: str = "workflow", client=None) -> str:
    settings = service.settings
    if not all(
        (
            settings.tasks_location,
            settings.tasks_queue,
            settings.worker_url,
            settings.tasks_service_account,
        )
    ):
        raise DomainError("DISPATCH_NOT_CONFIGURED", "Cloud Tasks transport is not configured")
    if not settings.tasks_service_account.endswith(
        "@your-gcp-project-id.iam.gserviceaccount.com"
    ):
        raise DomainError("INVALID_CONFIG", "Dedicated official-project service account required")
    if purpose == "workflow":
        if service.execution_disabled():
            raise DomainError("EXECUTION_DISABLED", "Worker execution is disabled")
        row = service.get("workflow_runs", resource_id)
        if not row or row.data["state"] != "queued":
            raise DomainError("INVALID_TRANSITION", "Only queued operations can be dispatched")
    elif purpose in ("export", "erase"):
        row = service.repo.get(service.p, "privacy_runs", resource_id)
        if not row or row.data["kind"] != purpose:
            raise DomainError("NOT_FOUND", "Privacy operation not found")
    else:
        raise DomainError("INVALID_INPUT", "Invalid dispatch purpose")
    previous = row.data.get("last_dispatched_at")
    if previous and datetime.fromisoformat(previous) + timedelta(minutes=45) > now():
        return row.data["dispatch_id"]
    url = validate_url(settings.worker_url)
    ticket = sign_scope(settings, service.p, resource_id, purpose)
    client = client or tasks_v2.CloudTasksClient()
    parent = client.queue_path(settings.project_id, settings.tasks_location, settings.tasks_queue)
    task_id = hashlib.sha256(
        f"{settings.namespace}:{service.p.tenant_id}:{resource_id}:{purpose}:{row.version}".encode()
    ).hexdigest()
    task = {
        "name": f"{parent}/tasks/{task_id}",
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": url,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(
                {"schema_version": "1.0", "ticket": ticket, "purpose": purpose}
            ).encode(),
            "oidc_token": {
                "service_account_email": settings.tasks_service_account,
                "audience": settings.tasks_audience or settings.worker_url,
            },
        },
    }
    try:
        client.create_task(request={"parent": parent, "task": task}, timeout=15)
    except AlreadyExists:
        pass
    target = f"{'workflow_runs' if purpose == 'workflow' else 'privacy_runs'}/{resource_id}"

    def remember(rows):
        current = rows[target]
        if not current or current.version != row.version:
            return {}
        return {
            target: current.model_copy(
                update={
                    "data": {
                        **current.data,
                        "dispatch_id": task_id,
                        "last_dispatched_at": now().isoformat(),
                    },
                    "version": current.version + 1,
                    "updated_at": now(),
                }
            )
        }

    service.repo.transact(service.p, [target], remember, allow_locked=purpose == "erase")
    return task_id
