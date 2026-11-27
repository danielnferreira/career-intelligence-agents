import asyncio
import logging
from functools import lru_cache
from typing import Literal

from agents_runtime.providers.base import (
    KillSwitchActiveError,
    ProviderError,
    ProviderTimeoutError,
    QuotaExceededError,
    SchemaValidationError,
)
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token
from pydantic import BaseModel, ConfigDict, SecretStr
from starlette.concurrency import run_in_threadpool

from career_worker.client import ApiError, LeaseHeartbeat, Settings, WorkClient
from career_worker.discovery import discover
from career_worker.pipeline import execute_profile_work

logger = logging.getLogger("career.worker")

_SAFE_VALUE_ERROR_CODES: dict[str, str] = {
    "FACT_QA_BLOCKED": "QA_BLOCKED",
    "DOCUMENT_QA_BLOCKED": "QA_BLOCKED",
    "SOURCE_LANGUAGE_MISMATCH": "EXTRACTION_INVALID",
    "SOURCE_INTEGRITY_ERROR": "EXTRACTION_INVALID",
    "CHECKPOINT_SOURCE_MISMATCH": "EXTRACTION_INVALID",
    "EXTRACTION_INVALID": "EXTRACTION_INVALID",
    "TEMPLATE_REQUIRED": "TEMPLATE_REQUIRED",
    "MODEL_INPUT_TOO_LARGE": "MODEL_INPUT_TOO_LARGE",
    "UNSUPPORTED_OPERATION": "UNSUPPORTED_OPERATION",
    "CANCELLED": "CANCELLED",
}


def classify_error_code(error: Exception) -> str:
    """Map exceptions to safe, non-PII, actionable allowlisted error codes."""
    if isinstance(error, KillSwitchActiveError):
        return "KILL_SWITCH_ACTIVE"
    if isinstance(error, QuotaExceededError):
        return "QUOTA_EXCEEDED"
    if isinstance(error, (ProviderTimeoutError, TimeoutError)):
        return "TIMEOUT"
    if isinstance(error, SchemaValidationError):
        return "SCHEMA_VALIDATION_FAILED"
    if isinstance(error, ProviderError):
        return "PROVIDER_ERROR"
    if isinstance(error, ValueError) and error.args:
        raw = str(error.args[0])
        if raw in _SAFE_VALUE_ERROR_CODES:
            return _SAFE_VALUE_ERROR_CODES[raw]
        if raw.startswith("UNSUPPORTED_") or raw.startswith("EXTRACTION_"):
            return "EXTRACTION_INVALID"
    return "PIPELINE_FAILED"


@lru_cache
def settings():
    return Settings()


async def authenticate(request: Request):
    config = settings()
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Service identity required")
    try:
        claims = await run_in_threadpool(
            verify_oauth2_token, authorization[7:], GoogleRequest(), config.audience
        )
        if claims.get("email") != config.tasks_email or claims.get("email_verified") is not True:
            raise ValueError
    except Exception:
        raise HTTPException(403, "Service identity not authorized") from None


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    schema_version: Literal["1.0"]
    ticket: SecretStr
    purpose: Literal["workflow", "export", "erase"]


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def limit_body(request, call_next):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 8192:
            return JSONResponse({"error": "BODY_TOO_LARGE"}, status_code=413)
    request._body = bytes(body)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def invalid_task(request, exception):
    return JSONResponse({"error": "INVALID_TASK"}, status_code=422)


@app.get("/health/live")
def live():
    return {"status": "live"}


def execute(task: Task):
    client = WorkClient(settings(), task.ticket)
    try:
        if task.purpose != "workflow":
            for _ in range(100):
                result = client.json("POST", "/internal/privacy/advance")
                if result["data"]["state"] in ("erased", "completed"):
                    return {"status": result["data"]["state"]}
            raise HTTPException(503, "Privacy operation requires another bounded attempt")
        claim = client.claim()
        if claim["run"]["data"]["state"] != "running":
            return {"status": claim["run"]["data"]["state"]}
        try:
            with LeaseHeartbeat(client):
                if client.event["operation"] in ("search", "import_url"):
                    asyncio.run(discover(client))
                elif client.event["operation"] in ("match", "resume"):
                    execute_profile_work(client, claim)
                else:
                    raise ValueError("UNSUPPORTED_OPERATION")
        except Exception as error:
            # Persist only an allowlisted actionable code; never serialize provider errors or PII.
            error_code = classify_error_code(error)
            logger.warning(
                "workflow_failed error_type=%s error_code=%s",
                type(error).__name__,
                error_code,
            )
            client.json(
                "POST",
                "/internal/work/complete",
                json={"success": False, "error_code": error_code},
            )
            raise HTTPException(503, "Workflow attempt failed") from None
        result = client.json("POST", "/internal/work/complete", json={"success": True})
        return {"status": result["data"]["state"]}
    except ApiError as error:
        raise HTTPException(503, "API workflow control rejected this attempt") from error
    finally:
        client.close()


@app.post("/", dependencies=[Depends(authenticate)])
def task(input: Task):
    return execute(input)
