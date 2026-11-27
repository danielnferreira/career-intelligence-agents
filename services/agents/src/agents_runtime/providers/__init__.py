"""Pluggable LLM providers for Agentes de Vagas."""

from agents_runtime.providers.base import (
    KillSwitchActiveError,
    KillSwitchChecker,
    LLMInvocationContext,
    LLMProvider,
    LLMResult,
    ModelRoutingConfig,
    ModelTier,
    ProviderError,
    ProviderTimeoutError,
    QuotaExceededError,
    QuotaGuard,
    SchemaValidationError,
)
from agents_runtime.providers.vertex import (
    FirestoreKillSwitchChecker,
    VertexAIGeminiProvider,
    VertexProviderConfig,
    estimate_cost_usd,
    is_kill_switch_enabled,
)

__all__ = [
    "FirestoreKillSwitchChecker",
    "KillSwitchActiveError",
    "KillSwitchChecker",
    "LLMInvocationContext",
    "LLMProvider",
    "LLMResult",
    "ModelRoutingConfig",
    "ModelTier",
    "ProviderError",
    "ProviderTimeoutError",
    "QuotaExceededError",
    "QuotaGuard",
    "SchemaValidationError",
    "VertexAIGeminiProvider",
    "VertexProviderConfig",
    "estimate_cost_usd",
    "is_kill_switch_enabled",
]
