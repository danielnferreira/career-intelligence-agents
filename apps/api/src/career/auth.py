import hashlib
from functools import lru_cache
from threading import Lock

import firebase_admin
from fastapi import HTTPException, Request
from firebase_admin import auth
from starlette.concurrency import run_in_threadpool

from career.config import Settings
from career.models import Principal

_initialization_lock = Lock()


@lru_cache
def firebase_app():
    with _initialization_lock:
        try:
            return firebase_admin.get_app("career-api")
        except ValueError:
            return firebase_admin.initialize_app(
                options={"projectId": Settings().project_id}, name="career-api"
            )


async def authenticate(request: Request) -> Principal:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    try:
        claims = await run_in_threadpool(
            auth.verify_id_token, authorization[7:], app=firebase_app(), check_revoked=True
        )
        uid = claims["uid"]
        # Personal tenant derives from verified uid; client-supplied tenant IDs are never trusted.
        tenant = hashlib.sha256(uid.encode()).hexdigest()
        return Principal(user_id=uid, tenant_id=tenant)
    except Exception:
        raise HTTPException(401, "Invalid or expired identity") from None
