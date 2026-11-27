"""Vertex AI Gemini provider using ADC (no hardcoded API keys or SA JSON files)."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import Any, TypeVar

import structlog
from pydantic import BaseModel, ValidationError

from agents_runtime.providers.base import (
    KillSwitchActiveError,
    KillSwitchChecker,
    LLMInvocationContext,
    LLMProvider,
    LLMResult,
    ModelRoutingConfig,
    ProviderError,
    ProviderTimeoutError,
    QuotaExceededError,
    QuotaGuard,
    SchemaValidationError,
)
from agents_runtime.schemas.workflow import UsageTelemetry

SchemaT = TypeVar("SchemaT", bound=BaseModel)

logger = structlog.get_logger("agents_runtime.providers.vertex")

# Approximate USD per 1M tokens for transparent cost estimation ledger
_ESTIMATED_COST_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.00),
}


def estimate_cost_usd(model_name: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """Estimate USD cost for telemetry ledger without external billing calls."""
    if model_name not in _ESTIMATED_COST_PER_1M:
        return None
    in_rate, out_rate = _ESTIMATED_COST_PER_1M[model_name]
    if model_name == "gemini-2.5-pro" and prompt_tokens > 200000:
        in_rate, out_rate = 2.50, 15.00
    return round(
        (prompt_tokens / 1_000_000) * in_rate + (completion_tokens / 1_000_000) * out_rate, 6
    )


def is_kill_switch_enabled(override: bool | None = None) -> bool:
    """Check runtime AI kill switch via explicit config override or AI_KILL_SWITCH env var."""
    if override is not None:
        return override
    raw = os.getenv("AI_KILL_SWITCH", "false").strip().lower()
    return raw in {"1", "true", "yes", "on"}


class FirestoreKillSwitchChecker:
    """Reads `config/ai_control.paused` from Firestore with a TTL cache (fail-closed)."""

    def __init__(
        self,
        *,
        client: Any | None = None,
        project_id: str | None = None,
        collection_name: str = "config",
        document_id: str = "ai_control",
        ttl_seconds: float = 30.0,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._project_id = project_id or os.getenv("GCP_PROJECT_ID", "your-gcp-project-id")
        self._collection_name = collection_name
        self._document_id = document_id
        self._ttl_seconds = ttl_seconds
        self._clock_fn = clock_fn
        self._cached_paused: bool | None = None
        self._cache_expires_at: float = 0.0

    def _get_client(self) -> Any:
        if self._client is None:
            from google.cloud import firestore

            self._client = firestore.Client(project=self._project_id)
        return self._client

    def is_paused(self) -> bool:
        now = self._clock_fn()
        if self._cached_paused is not None and now < self._cache_expires_at:
            return self._cached_paused
        try:
            snap = (
                self._get_client()
                .collection(self._collection_name)
                .document(self._document_id)
                .get()
            )
            if not snap or not getattr(snap, "exists", False):
                paused = True
            else:
                data = snap.to_dict() or {}
                paused = data.get("paused") is not False
            self._cached_paused = paused
            self._cache_expires_at = now + self._ttl_seconds
            return paused
        except Exception as exc:
            # Fail-closed: if the durable kill-switch flag cannot be read, pause AI execution
            logger.error("kill_switch_read_failed_closed", error_type=type(exc).__name__)
            return True


@dataclass
class VertexProviderConfig:
    """Configuration for VertexAIGeminiProvider (uses ADC exclusively)."""

    project_id: str = field(
        default_factory=lambda: os.getenv("GCP_PROJECT_ID", "your-gcp-project-id")
    )
    vertex_location: str = field(
        default_factory=lambda: os.getenv("VERTEX_LOCATION", "us-central1")
    )
    routing: ModelRoutingConfig = field(default_factory=ModelRoutingConfig)
    timeout_seconds: float = 30.0
    max_output_tokens: int = 4096
    max_retries: int = 2
    base_backoff_seconds: float = 0.5
    kill_switch_override: bool | None = None


class VertexAIGeminiProvider(LLMProvider):
    """Vertex AI Gemini provider via `google-genai` SDK using ADC.

    - Never accepts or hardcodes API keys or SA key files.
    - Enforces runtime kill-switch before any network call.
    - Enforces per-call timeout and bounded exponential-backoff retries.
    - Validates every response with strict Pydantic v2 schemas.
    - Emits zero-PII structured logs and UsageTelemetry.
    """

    def __init__(
        self,
        config: VertexProviderConfig | None = None,
        *,
        client_factory: Callable[[str, str], Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        kill_switch_checker: KillSwitchChecker | None = None,
        quota_guard: QuotaGuard | None = None,
        attempt_observer: Callable[[UsageTelemetry], None] | None = None,
    ) -> None:
        self.config = config or VertexProviderConfig()
        self._client_factory = client_factory or self._default_client_factory
        self._sleep_fn = sleep_fn
        self._kill_switch_checker = kill_switch_checker
        self._quota_guard = quota_guard
        self._attempt_observer = attempt_observer
        self._client: Any | None = None

    def _default_client_factory(self, project_id: str, location: str) -> Any:
        from google import genai

        # Uses Application Default Credentials (Workload Identity / ADC) exclusively
        return genai.Client(
            vertexai=True,
            project=project_id,
            location=location,
            http_options={
                "timeout": int(self.config.timeout_seconds * 1000),
                "retry_options": {"attempts": 1},
            },
        )

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = self._client_factory(
                self.config.project_id,
                self.config.vertex_location,
            )
        return self._client

    def _invoke_once(
        self,
        *,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
        temperature: float,
    ) -> tuple[str, int, int, bool]:
        client = self._get_client()

        def _call() -> Any:
            return client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config={
                    "system_instruction": system_prompt,
                    "temperature": temperature,
                    "response_mime_type": "application/json",
                    "response_json_schema": response_schema.model_json_schema(),
                    "max_output_tokens": self.config.max_output_tokens,
                },
            )

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(_call)
        try:
            response = future.result(timeout=self.config.timeout_seconds)
        except FuturesTimeoutError as exc:
            future.cancel()
            raise ProviderTimeoutError() from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        text = getattr(response, "text", None)
        if not text:
            raise ProviderError("Empty response from Vertex AI model", error_code="empty_response")

        usage = getattr(response, "usage_metadata", None)
        prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        completion_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        completion_tokens += int(getattr(usage, "thoughts_token_count", 0) or 0)
        return text, prompt_tokens, completion_tokens, usage is not None

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
        context: LLMInvocationContext,
        temperature: float = 0.0,
    ) -> LLMResult[SchemaT]:
        model_name = self.config.routing.resolve(context.tier)
        paused = is_kill_switch_enabled(self.config.kill_switch_override)
        if not paused and self._kill_switch_checker is not None:
            try:
                paused = bool(self._kill_switch_checker.is_paused())
            except Exception as exc:
                # Fail-closed on kill-switch checker error
                logger.error("kill_switch_checker_error_fail_closed", error_type=type(exc).__name__)
                paused = True
        if paused:
            logger.warning(
                "llm_kill_switch_blocked",
                run_id=context.run_id,
                tenant_id=context.tenant_id,
                correlation_id=context.correlation_id,
                agent_name=context.agent_name,
                model_name=model_name,
            )
            raise KillSwitchActiveError()

        last_exc: Exception | None = None
        invocation_id = uuid.uuid4().hex
        for attempt in range(self.config.max_retries + 1):
            if is_kill_switch_enabled(self.config.kill_switch_override):
                raise KillSwitchActiveError()
            if self._kill_switch_checker is not None and self._kill_switch_checker.is_paused():
                raise KillSwitchActiveError()
            if self._quota_guard is not None:
                try:
                    self._quota_guard.check_and_reserve(
                        tenant_id=context.tenant_id,
                        run_id=context.run_id,
                        agent_name=context.agent_name,
                        idempotency_key=f"{invocation_id}:{attempt}",
                    )
                except QuotaExceededError:
                    raise
                except Exception as exc:
                    # Fail-closed if durable quota backend is unavailable
                    raise QuotaExceededError("Quota check failed closed") from exc

            started = time.perf_counter()
            try:
                raw_json, prompt_tokens, completion_tokens, usage_known = self._invoke_once(
                    model_name=model_name,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_schema=response_schema,
                    temperature=temperature,
                )
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                total_tokens = prompt_tokens + completion_tokens
                telemetry = UsageTelemetry(
                    run_id=context.run_id,
                    tenant_id=context.tenant_id,
                    correlation_id=context.correlation_id,
                    workflow_name=context.workflow_name,
                    agent_name=context.agent_name,
                    model_name=model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    latency_ms=latency_ms,
                    estimated_cost_usd=estimate_cost_usd(
                        model_name, prompt_tokens, completion_tokens
                    )
                    if usage_known
                    else None,
                    usage_known=usage_known,
                    kill_switch_active=False,
                    success=True,
                )
                try:
                    parsed = response_schema.model_validate_json(raw_json)
                except ValidationError as exc:
                    if self._attempt_observer:
                        self._attempt_observer(
                            telemetry.model_copy(
                                update={"success": False, "error_code": "SCHEMA_VALIDATION_FAILED"}
                            )
                        )
                    raise SchemaValidationError("Model output failed schema validation") from exc
                if self._attempt_observer:
                    try:
                        self._attempt_observer(telemetry)
                    except Exception:
                        # Do not make another paid call when usage persistence failed.
                        raise QuotaExceededError("Usage recording failed closed") from None
                logger.info(
                    "llm_call_succeeded",
                    run_id=context.run_id,
                    tenant_id=context.tenant_id,
                    correlation_id=context.correlation_id,
                    agent_name=context.agent_name,
                    model_name=model_name,
                    total_tokens=total_tokens,
                    latency_ms=latency_ms,
                )
                return LLMResult(parsed=parsed, telemetry=telemetry)
            except (KillSwitchActiveError, QuotaExceededError, SchemaValidationError):
                raise
            except Exception as exc:
                if self._attempt_observer:
                    try:
                        self._attempt_observer(
                            UsageTelemetry(
                                run_id=context.run_id,
                                tenant_id=context.tenant_id,
                                correlation_id=context.correlation_id,
                                workflow_name=context.workflow_name,
                                agent_name=context.agent_name,
                                model_name=model_name,
                                latency_ms=(time.perf_counter() - started) * 1000,
                                estimated_cost_usd=None,
                                usage_known=False,
                                success=False,
                                error_code="PROVIDER_FAILED",
                            )
                        )
                    except Exception:
                        raise QuotaExceededError("Usage recording failed closed") from None
                last_exc = exc
                logger.warning(
                    "llm_call_failed",
                    run_id=context.run_id,
                    tenant_id=context.tenant_id,
                    correlation_id=context.correlation_id,
                    agent_name=context.agent_name,
                    model_name=model_name,
                    attempt=attempt + 1,
                    max_attempts=self.config.max_retries + 1,
                    error_type=type(exc).__name__,
                )
                if attempt < self.config.max_retries:
                    backoff = self.config.base_backoff_seconds * (2**attempt)
                    self._sleep_fn(backoff)

        if isinstance(last_exc, ProviderError):
            raise last_exc
        raise ProviderError(
            f"Vertex AI provider failed after {self.config.max_retries + 1} attempts: "
            "provider unavailable",
            error_code="provider_exhausted",
        ) from last_exc
