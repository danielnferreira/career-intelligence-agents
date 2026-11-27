"""Pluggable LLM provider abstractions, model routing, and error hierarchy."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from agents_runtime.schemas.workflow import UsageTelemetry

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class ModelTier(StrEnum):
    FLASH = "flash"
    PRO = "pro"


class ProviderError(RuntimeError):
    """Base error for LLM provider failures. Never swallowed as fake success."""

    def __init__(self, message: str, *, error_code: str = "provider_error") -> None:
        super().__init__(message)
        self.error_code = error_code


class KillSwitchActiveError(ProviderError):
    """Raised when runtime AI kill switch is active."""

    def __init__(self, message: str = "AI execution halted: AI_KILL_SWITCH is enabled.") -> None:
        super().__init__(message, error_code="kill_switch_active")


class ProviderTimeoutError(ProviderError):
    """Raised when an LLM call exceeds its configured timeout."""

    def __init__(self, message: str = "LLM provider call timed out.") -> None:
        super().__init__(message, error_code="provider_timeout")


class SchemaValidationError(ProviderError):
    """Raised when LLM structured output fails strict Pydantic v2 validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="schema_validation_failed")


class QuotaExceededError(ProviderError):
    """Raised when a per-tenant or global durable AI quota cap is exceeded (or unavailable)."""

    def __init__(self, message: str = "AI quota exceeded or unavailable (fail-closed).") -> None:
        super().__init__(message, error_code="quota_exceeded")


@runtime_checkable
class KillSwitchChecker(Protocol):
    """Runtime kill-switch checker (e.g., Firestore `config/ai_control.paused` + TTL cache)."""

    def is_paused(self) -> bool:
        """Return True if AI execution must be paused (must fail-closed on errors)."""
        ...


@runtime_checkable
class QuotaGuard(Protocol):
    """Durable per-tenant & global AI quota guard wired before every LLM invocation."""

    def check_and_reserve(
        self,
        *,
        tenant_id: str,
        run_id: str,
        agent_name: str,
        idempotency_key: str | None = None,
    ) -> None:
        """Reserve quota atomically or raise QuotaExceededError (must fail-closed)."""
        ...


@dataclass(frozen=True)
class LLMInvocationContext:
    """Tenant- and run-scoped metadata attached to every LLM call."""

    run_id: str
    tenant_id: str
    correlation_id: str
    workflow_name: str
    agent_name: str
    tier: ModelTier = ModelTier.FLASH


@dataclass(frozen=True)
class LLMResult[SchemaT]:
    """Validated structured response plus zero-PII usage telemetry."""

    parsed: SchemaT
    telemetry: UsageTelemetry


@dataclass(frozen=True)
class ModelRoutingConfig:
    """Configurable Vertex AI Gemini model routing (Flash vs Pro)."""

    flash_model: str = field(
        default_factory=lambda: os.getenv("VERTEX_FLASH_MODEL", "gemini-2.5-flash")
    )
    pro_model: str = field(default_factory=lambda: os.getenv("VERTEX_PRO_MODEL", "gemini-2.5-pro"))

    def resolve(self, tier: ModelTier) -> str:
        return self.pro_model if tier == ModelTier.PRO else self.flash_model


class LLMProvider(ABC):
    """Pluggable LLM provider interface for semantic agent nodes."""

    @abstractmethod
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
        context: LLMInvocationContext,
        temperature: float = 0.0,
    ) -> LLMResult[SchemaT]:
        """Invoke the LLM and return a strictly validated Pydantic v2 model + telemetry."""
        ...
