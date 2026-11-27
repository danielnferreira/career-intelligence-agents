import hashlib
import re
import time
from functools import lru_cache
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from strawberry.fastapi import GraphQLRouter

from career.auth import authenticate
from career.config import Settings
from career.documents import validate_pdf
from career.graphql import schema
from career.limits import IngressLimiter, consume_request
from career.models import Principal
from career.repository import AccountLocked, Conflict, FirestoreRepository
from career.service import DomainError, Service
from career.storage import GCSStorage
from career.telemetry import request_metric


@lru_cache
def repository():
    settings = Settings()
    return FirestoreRepository(settings.project_id, settings.firestore_database, settings.namespace)


@lru_cache
def storage():
    settings = Settings()
    if not settings.storage_bucket:
        raise HTTPException(503, "Private storage is not configured")
    return GCSStorage(settings.project_id, settings.storage_bucket)


def create_app() -> FastAPI:
    settings = Settings()
    app = FastAPI(title="Agentes de Vagas API", version="0.1.0", docs_url=None, redoc_url=None)
    ingress = IngressLimiter()
    readiness = {"checked_at": 0.0, "ready": False}
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
        expose_headers=["X-Correlation-ID", "Content-Disposition"],
    )

    @app.exception_handler(DomainError)
    async def domain_error(request, error):
        return JSONResponse(
            {"code": error.code, "message": error.message},
            status_code=429 if error.code in ("RATE_LIMIT", "CONCURRENCY_LIMIT") else 409,
        )

    @app.exception_handler(Conflict)
    async def conflict(request, error):
        return JSONResponse(
            {"code": "CONFLICT", "message": "Resource version changed"}, status_code=409
        )

    @app.exception_handler(AccountLocked)
    async def locked(request, error):
        return JSONResponse({"code": "ACCOUNT_LOCKED"}, status_code=423)

    @app.middleware("http")
    async def security(request: Request, call_next):
        started = time.monotonic()
        correlation = request.headers.get("x-correlation-id", "")
        request.state.correlation = (
            correlation if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", correlation) else uuid4().hex
        )
        if (
            not request.url.path.startswith("/health/")
            and request.method != "OPTIONS"
            and not ingress.allow(request.client.host if request.client else "unknown")
        ):
            return JSONResponse(
                {"code": "RATE_LIMIT", "message": "Ingress rate limit exceeded"},
                status_code=429,
                headers={
                    "X-Correlation-ID": request.state.correlation,
                    "Cache-Control": "no-store",
                },
            )
        if request.method == "POST":
            chunks = bytearray()
            async for chunk in request.stream():
                chunks.extend(chunk)
                if len(chunks) > settings.max_body_bytes:
                    return Response(status_code=413)
            request._body = bytes(chunks)
        try:
            response = await call_next(request)
        except Exception:
            response = JSONResponse(
                {"code": "UNAVAILABLE", "message": "Service temporarily unavailable"},
                status_code=503,
            )
        response.headers["X-Correlation-ID"] = request.state.correlation
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        route = request.scope.get("route")
        request_metric(
            getattr(route, "path", "")
            or ("/graphql" if request.url.path == "/graphql" else "unmatched"),
            request.method,
            response.status_code,
            (time.monotonic() - started) * 1000,
            request.state.correlation,
        )
        return response

    def principal(request: Request, p: Principal = Depends(authenticate)) -> Principal:
        consume_request(Service(repository(), p, request.state.correlation, settings.kill_switch))
        return p

    def get_service(request: Request, p: Principal = Depends(principal)) -> Service:
        from career.dispatch import dispatch

        return Service(
            repository(),
            p,
            request.state.correlation,
            settings.kill_switch,
            publisher=dispatch if settings.tasks_queue else None,
        )

    async def context(s: Service = Depends(get_service)):
        return {"service": s}

    app.include_router(
        GraphQLRouter(
            schema, context_getter=context, graphql_ide=None, allow_queries_via_get=False
        ),
        prefix="/graphql",
    )

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        stamp = time.monotonic()
        if stamp - readiness["checked_at"] > 15:
            try:
                storage().check_ready()
                repository().client.document(f"environments/{settings.namespace}").get(timeout=5)
                readiness["ready"] = True
            except Exception:
                readiness["ready"] = False
            readiness["checked_at"] = stamp
        return JSONResponse(
            {"status": "ready" if readiness["ready"] else "not_ready"},
            status_code=200 if readiness["ready"] else 503,
        )

    @app.post("/v1/templates/{language}", status_code=201)
    async def upload(language: str, request: Request, s: Service = Depends(get_service)):
        if language not in ("PT", "EN"):
            raise HTTPException(422, "Language must be PT or EN")
        if request.headers.get("content-type", "").split(";")[0] != "application/pdf":
            raise HTTPException(415, "application/pdf required")
        content = await request.body()
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "PDF exceeds 10 MiB")
        try:
            metadata = await run_in_threadpool(validate_pdf, content)
        except ValueError:
            raise HTTPException(422, "Invalid or unsupported PDF") from None
        digest = metadata["sha256"]
        template_id = hashlib.sha256(f"{language}:{digest}".encode()).hexdigest()
        key = f"{settings.namespace}/tenants/{s.p.tenant_id}/originals/{language}/{digest}.pdf"
        existing = await run_in_threadpool(s.get, "resume_templates", template_id)
        if existing:
            return existing.model_dump(mode="json")
        try:
            upload_lease = await run_in_threadpool(s.begin_upload)
        except DomainError:
            raise
        try:
            await run_in_threadpool(storage().put_original, key, content)
            entity = await run_in_threadpool(
                s.create_immutable,
                "resume_templates",
                template_id,
                {
                    **metadata,
                    "language": language,
                    "object_key": key,
                    "filename": f"CV_Candidate_2026_{language}.pdf",
                    "source": "authenticated_upload",
                },
            )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "Private storage temporarily unavailable") from None
        finally:
            await run_in_threadpool(s.end_upload, upload_lease)
        return entity.model_dump(mode="json")

    @app.get("/v1/templates/{template_id}/download")
    def download(template_id: str, s: Service = Depends(get_service)):
        if not re.fullmatch(r"[a-f0-9]{64}", template_id):
            raise HTTPException(404, "Template not found")
        template = s.get("resume_templates", template_id)
        if not template:
            raise HTTPException(404, "Template not found")
        content = storage().read(template.data["object_key"])
        if hashlib.sha256(content).hexdigest() != template.data["sha256"]:
            raise HTTPException(503, "Integrity verification failed")
        return Response(
            content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{template.data["filename"]}"'},
        )

    from career.routes import install_routes

    install_routes(app, get_service, storage, repository, settings, authenticate)
    return app


app = create_app()
