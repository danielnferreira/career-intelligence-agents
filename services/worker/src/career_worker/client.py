import hashlib
import json
import threading
from typing import Literal
from urllib.parse import urlsplit

import httpx
from google.auth.transport.requests import Request
from google.oauth2.id_token import fetch_id_token
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WORKER_", hide_input_in_errors=True)
    project_id: str = "your-gcp-project-id"
    api_url: str
    api_audience: str
    audience: str
    tasks_email: str = "sa-tasks-invoker@your-gcp-project-id.iam.gserviceaccount.com"
    max_jobs: int = 5
    greenhouse_boards: list[str] = []
    lever_companies: list[str] = []

    @model_validator(mode="after")
    def validate_origins(self):
        for value in (self.api_url, self.api_audience, self.audience):
            parsed = urlsplit(value)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                raise ValueError("Explicit HTTPS worker and API endpoints are required")
        if self.max_jobs < 1 or self.max_jobs > 50:
            raise ValueError("Job batch limit must be between 1 and 50")
        return self


class ApiError(RuntimeError):
    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.code, self.status = code, status


class WorkClient:
    def __init__(self, settings: Settings, ticket: SecretStr):
        self.settings, self.ticket = settings, ticket
        self.lease = ""
        self.event: dict = {}
        self.preferences: dict = {}
        self.cancelled = threading.Event()
        self.http = httpx.Client(base_url=settings.api_url, timeout=45, follow_redirects=False)

    def check_cancelled(self) -> None:
        if self.cancelled.is_set():
            raise ValueError("CANCELLED")

    def request(self, method: str, path: str, **kwargs):
        # Obtain the ID token for the API audience using ADC. No signing key in the worker.
        identity = fetch_id_token(Request(), self.settings.api_audience)
        response = self.http.request(
            method,
            path,
            headers={
                "Authorization": f"Bearer {identity}",
                "X-Work-Ticket": self.ticket.get_secret_value(),
                "X-Lease-Token": self.lease,
            },
            **kwargs,
        )
        if not response.is_success:
            # Never propagate response bodies containing private provider or candidate data.
            raise ApiError(f"API_HTTP_{response.status_code}", response.status_code)
        return response

    def json(self, method: str, path: str, **kwargs):
        return self.request(method, path, **kwargs).json()

    def claim(self):
        result = self.json("POST", "/internal/work/claim")
        self.event = result["run"]["data"]["event"]
        self.lease = result["run"]["data"]["claim_token"]
        self.preferences = (result.get("preferences") or {}).get("data") or {}
        return result

    def heartbeat(self):
        result = self.json("POST", "/internal/work/heartbeat")
        if result.get("data", {}).get("state") in ("cancel_requested", "cancelled"):
            self.cancelled.set()
        return result

    def close(self):
        self.http.close()


class LeaseHeartbeat:
    """Bounded background lease heartbeat that propagates cancellation and terminates cleanly."""

    def __init__(self, client: WorkClient, interval_seconds: float = 20.0):
        self._client = client
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self._client.heartbeat()
            except Exception:
                # Lost lease or cancellation from API: propagate cancellation and exit loop.
                self._client.cancelled.set()
                return
            if self._client.cancelled.is_set():
                return

    def __enter__(self):
        self._thread = threading.Thread(target=self._run, name="lease-heartbeat", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        return False


class ApiQuotaGuard:
    def __init__(self, client: WorkClient):
        self.client = client
        self.max_tokens = 100000

    def check_and_reserve(self, *, tenant_id, run_id, agent_name, idempotency_key=None):
        from agents_runtime.providers.base import QuotaExceededError

        if (tenant_id, run_id) != (self.client.event["tenant_id"], self.client.event["run_id"]):
            raise QuotaExceededError()
        try:
            self.client.json(
                "POST",
                "/internal/work/reserve-call",
                json={
                    "agent_name": agent_name,
                    "idempotency_key": idempotency_key,
                    "max_tokens": self.max_tokens,
                },
            )
        except Exception:
            raise QuotaExceededError() from None


class ApiProvider:
    """Mandatory durable guard and usage publishing around the real Vertex provider."""

    def __init__(self, client: WorkClient):
        from agents_runtime.providers.vertex import VertexAIGeminiProvider, VertexProviderConfig

        self.client = client
        self.guard = ApiQuotaGuard(client)
        self.provider = VertexAIGeminiProvider(
            config=VertexProviderConfig(
                project_id=client.settings.project_id, kill_switch_override=None
            ),
            quota_guard=self.guard,
            attempt_observer=self.record_attempt,
        )

    def generate_structured(self, **kwargs):
        self.provider.config.max_output_tokens = (
            8192
            if kwargs["context"].agent_name in ("source_extraction", "matching_gap", "cv_architect")
            else 4096
        )
        # Conservative ~3 UTF-8 bytes per token estimate; output is capped by max_output_tokens.
        raw_bytes = (
            len(kwargs["system_prompt"].encode())
            + len(kwargs["user_prompt"].encode())
            + len(json.dumps(kwargs["response_schema"].model_json_schema()).encode())
        )
        self.guard.max_tokens = (raw_bytes // 3) + self.provider.config.max_output_tokens + 2048
        if self.guard.max_tokens > 100000:
            raise ValueError("MODEL_INPUT_TOO_LARGE")
        self.client.heartbeat()
        return self.provider.generate_structured(**kwargs)

    def record_attempt(self, telemetry):
        event_id = hashlib.sha256(
            json.dumps(telemetry.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()
        self.client.json(
            "POST",
            f"/internal/work/usage/{event_id}",
            json={
                "run_id": telemetry.run_id,
                "agent": telemetry.agent_name,
                "model": telemetry.model_name,
                "input_tokens": telemetry.prompt_tokens,
                "output_tokens": telemetry.completion_tokens,
                "estimated_cost_usd": telemetry.estimated_cost_usd,
                "latency_ms": telemetry.latency_ms,
                "usage_known": telemetry.usage_known,
                "success": telemetry.success,
                "error_code": telemetry.error_code,
            },
        )
