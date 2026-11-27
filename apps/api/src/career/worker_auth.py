import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException, Request
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token
from starlette.concurrency import run_in_threadpool

from career.config import Settings
from career.domain import Identifier
from career.models import Principal, StrictModel


class WorkScope(StrictModel):
    tenant_id: Identifier
    user_id: str
    resource_id: Identifier
    purpose: str
    expires_at: int


def sign_scope(settings: Settings, principal: Principal, resource_id: str, purpose: str) -> str:
    secret = settings.work_signing_secret.get_secret_value()
    if len(secret) < 32:
        raise HTTPException(503, "Worker capability signing is not configured")
    scope = WorkScope(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        resource_id=resource_id,
        purpose=purpose,
        expires_at=int(time.time()) + 3600,
    )
    payload = base64.urlsafe_b64encode(scope.model_dump_json().encode()).decode()
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_scope(settings: Settings, ticket: str) -> WorkScope:
    secret = settings.work_signing_secret.get_secret_value()
    if len(secret) < 32:
        raise HTTPException(503, "Worker capability signing is not configured")
    try:
        if len(ticket) > 4096:
            raise ValueError
        payload, signature = ticket.split(".")
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        scope = WorkScope.model_validate(json.loads(base64.urlsafe_b64decode(payload)))
        if scope.expires_at <= time.time():
            raise ValueError
        return scope
    except (ValueError, TypeError, KeyError):
        raise HTTPException(403, "Invalid or expired work capability") from None


async def authenticate_worker(request: Request):
    settings = Settings()
    if not settings.worker_audience or not settings.worker_emails:
        raise HTTPException(503, "Worker authentication is not configured")
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Worker identity required")
    try:
        claims = await run_in_threadpool(
            verify_oauth2_token, authorization[7:], GoogleRequest(), settings.worker_audience
        )
        email = claims.get("email", "")
        if (
            not claims.get("email_verified")
            or email not in settings.worker_emails
            or not email.endswith("@your-gcp-project-id.iam.gserviceaccount.com")
        ):
            raise ValueError
    except Exception:
        raise HTTPException(403, "Worker identity not authorized") from None


def scoped_service(request: Request, repo, settings: Settings):
    from career.dispatch import dispatch
    from career.service import Service

    scope = verify_scope(settings, request.headers.get("x-work-ticket", ""))
    principal = Principal(user_id=scope.user_id, tenant_id=scope.tenant_id)
    service = Service(
        repo,
        principal,
        request.state.correlation,
        settings.kill_switch,
        publisher=dispatch if settings.tasks_queue else None,
    )
    if scope.purpose == "workflow":
        run = service.get("workflow_runs", scope.resource_id)
        if (
            not run
            or run.data["event"]["tenant_id"] != scope.tenant_id
            or run.data["event"]["user_id"] != scope.user_id
        ):
            raise HTTPException(403, "Work scope is invalid")
    return service, scope
