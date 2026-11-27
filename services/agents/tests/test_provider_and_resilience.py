"""Tests for VertexAIGeminiProvider kill-switch, retries, timeouts, routing, and failure surfacing."""

from __future__ import annotations

import time

import pytest
from agents_runtime.checkpointer.memory import MemoryCheckpointer
from agents_runtime.graph.cv_tailoring_workflow import CVTailoringWorkflow
from agents_runtime.providers.base import (
    KillSwitchActiveError,
    LLMInvocationContext,
    ModelTier,
    ProviderError,
    ProviderTimeoutError,
    SchemaValidationError,
)
from agents_runtime.providers.vertex import VertexAIGeminiProvider, VertexProviderConfig
from agents_runtime.schemas.evidence import ProfileEvidenceBase
from agents_runtime.schemas.jobs import JobIntelligence
from agents_runtime.schemas.workflow import WorkflowState, WorkflowStatus
from pydantic import BaseModel


class _EchoModel(BaseModel):
    answer: str


def _ctx(tier: ModelTier = ModelTier.FLASH) -> LLMInvocationContext:
    return LLMInvocationContext(
        run_id="run_prov_1",
        tenant_id="tenant_daniel",
        correlation_id="corr_prov_1",
        workflow_name="unit_test",
        agent_name="echo",
        tier=tier,
    )


def test_kill_switch_blocks_provider_before_client_call(monkeypatch: pytest.MonkeyPatch) -> None:
    called = False

    class _NeverCalledClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                nonlocal called
                called = True
                return None

    monkeypatch.setenv("AI_KILL_SWITCH", "true")
    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(vertex_location="us-central1"),
        client_factory=lambda _p, _l: _NeverCalledClient(),
    )
    with pytest.raises(KillSwitchActiveError):
        provider.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )
    assert called is False


def test_workflow_surfaces_kill_switch_as_failed_never_fake_success(
    sample_profile: ProfileEvidenceBase,
    sample_job_intelligence: JobIntelligence,
) -> None:
    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(kill_switch_override=True),
        client_factory=lambda _p, _l: None,
    )
    workflow = CVTailoringWorkflow(provider=provider, checkpointer=MemoryCheckpointer())
    initial = WorkflowState(
        run_id="run_ks_fail",
        tenant_id=sample_profile.tenant_id,
        correlation_id="corr_ks",
        workflow_type="cv_tailoring",
        profile_evidence=sample_profile,
        target_job_intelligence=sample_job_intelligence,
    )
    final = workflow.invoke(initial)
    assert final.status == WorkflowStatus.FAILED
    assert final.ready_for_document_renderer is False
    assert any("kill_switch" in e.lower() for e in final.errors)


def test_vertex_provider_retries_with_backoff_and_routes_pro_vs_flash() -> None:
    attempts = 0
    sleeps: list[float] = []
    seen_models: list[str] = []

    class _Usage:
        prompt_token_count = 100
        candidates_token_count = 50

    class _Resp:
        text = '{"answer":"ok"}'
        usage_metadata = _Usage()

    class _FlakyClient:
        class models:
            @staticmethod
            def generate_content(**kwargs):
                nonlocal attempts
                seen_models.append(kwargs["model"])
                attempts += 1
                if attempts < 3:
                    raise RuntimeError("503 Service Unavailable")
                return _Resp()

    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(
            project_id="your-gcp-project-id",
            vertex_location="us-central1",
            max_retries=2,
            base_backoff_seconds=0.25,
            kill_switch_override=False,
        ),
        client_factory=lambda _p, _l: _FlakyClient(),
        sleep_fn=sleeps.append,
    )
    res = provider.generate_structured(
        system_prompt="sys",
        user_prompt="usr",
        response_schema=_EchoModel,
        context=_ctx(ModelTier.PRO),
    )
    assert res.parsed.answer == "ok"
    assert attempts == 3
    assert sleeps == [0.25, 0.5]
    assert seen_models == ["gemini-2.5-pro", "gemini-2.5-pro", "gemini-2.5-pro"]
    assert res.telemetry.total_tokens == 150
    assert res.telemetry.estimated_cost_usd > 0


def test_vertex_provider_timeout_schema_error_and_exhausted_failure() -> None:
    class _SlowClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                time.sleep(0.25)
                return None

    slow = VertexAIGeminiProvider(
        config=VertexProviderConfig(
            timeout_seconds=0.05, max_retries=0, kill_switch_override=False
        ),
        client_factory=lambda _p, _l: _SlowClient(),
    )
    with pytest.raises(ProviderTimeoutError):
        slow.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )

    class _BadJsonResp:
        text = '{"wrong": 1}'
        usage_metadata = None

    class _BadClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                return _BadJsonResp()

    bad = VertexAIGeminiProvider(
        config=VertexProviderConfig(max_retries=2, kill_switch_override=False),
        client_factory=lambda _p, _l: _BadClient(),
    )
    with pytest.raises(SchemaValidationError):
        bad.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )

    class _FailClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                raise RuntimeError("429 Resource Exhausted")

    failing = VertexAIGeminiProvider(
        config=VertexProviderConfig(
            max_retries=1, base_backoff_seconds=0.0, kill_switch_override=False
        ),
        client_factory=lambda _p, _l: _FailClient(),
    )
    with pytest.raises(ProviderError, match="provider unavailable"):
        failing.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )


def test_firestore_kill_switch_checker_ttl_and_fail_closed() -> None:
    from agents_runtime.providers.vertex import FirestoreKillSwitchChecker

    reads = 0
    paused_state = {"paused": True}

    class _Snap:
        exists = True

        def to_dict(self):
            return dict(paused_state)

    class _Doc:
        def get(self):
            nonlocal reads
            reads += 1
            return _Snap()

    class _Col:
        def document(self, _doc_id):
            return _Doc()

    class _Client:
        def collection(self, _name):
            return _Col()

    now = [100.0]
    checker = FirestoreKillSwitchChecker(
        client=_Client(),
        ttl_seconds=30.0,
        clock_fn=lambda: now[0],
    )
    assert checker.is_paused() is True
    assert checker.is_paused() is True  # Served from TTL cache
    assert reads == 1

    # Advance past TTL -> re-reads Firestore
    paused_state["paused"] = False
    now[0] = 135.0
    assert checker.is_paused() is False
    assert reads == 2

    # Failing Firestore client MUST fail-closed (True)
    class _BrokenClient:
        def collection(self, _name):
            raise RuntimeError("Firestore unavailable")

    broken_checker = FirestoreKillSwitchChecker(client=_BrokenClient())
    assert broken_checker.is_paused() is True

    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(kill_switch_override=False),
        client_factory=lambda _p, _l: None,
        kill_switch_checker=broken_checker,
    )
    with pytest.raises(KillSwitchActiveError):
        provider.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )


def test_quota_guard_blocks_over_quota_and_fails_closed() -> None:
    from agents_runtime.providers.base import QuotaExceededError

    class _BlockingQuotaGuard:
        def check_and_reserve(self, *, tenant_id, run_id, agent_name, idempotency_key=None):
            raise QuotaExceededError(f"Tenant {tenant_id} daily cap reached")

    called = False

    class _NeverCalledClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                nonlocal called
                called = True
                return None

    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(kill_switch_override=False),
        client_factory=lambda _p, _l: _NeverCalledClient(),
        quota_guard=_BlockingQuotaGuard(),
    )
    with pytest.raises(QuotaExceededError, match="daily cap reached"):
        provider.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )
    assert called is False

    # Backend error in QuotaGuard also fails closed with QuotaExceededError
    class _BrokenQuotaGuard:
        def check_and_reserve(self, **_kwargs):
            raise RuntimeError("Firestore transaction timeout")

    provider_broken = VertexAIGeminiProvider(
        config=VertexProviderConfig(kill_switch_override=False),
        client_factory=lambda _p, _l: _NeverCalledClient(),
        quota_guard=_BrokenQuotaGuard(),
    )
    with pytest.raises(QuotaExceededError, match="failed closed"):
        provider_broken.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )
    assert called is False


def test_unknown_model_cost_is_none_and_reasoning_tokens_counted() -> None:
    from agents_runtime.providers.base import ModelRoutingConfig
    from agents_runtime.providers.vertex import estimate_cost_usd

    assert estimate_cost_usd("gemini-unknown-preview", 1000, 500) is None

    class _UsageWithThoughts:
        prompt_token_count = 100
        candidates_token_count = 40
        thoughts_token_count = 60

    class _Resp:
        text = '{"answer":"thoughtful"}'
        usage_metadata = _UsageWithThoughts()

    class _Client:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                return _Resp()

    observed = []
    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(
            routing=ModelRoutingConfig(flash_model="gemini-unknown-preview"),
            kill_switch_override=False,
        ),
        client_factory=lambda _p, _l: _Client(),
        attempt_observer=observed.append,
    )
    res = provider.generate_structured(
        system_prompt="sys",
        user_prompt="usr",
        response_schema=_EchoModel,
        context=_ctx(),
    )
    assert res.telemetry.prompt_tokens == 100
    assert res.telemetry.completion_tokens == 100  # 40 candidates + 60 thoughts
    assert res.telemetry.total_tokens == 200
    assert res.telemetry.estimated_cost_usd is None
    assert len(observed) == 1
    assert observed[0].success is True


def test_observer_records_retries_and_persistence_failure_prevents_second_paid_call() -> None:
    from agents_runtime.providers.base import QuotaExceededError

    # 1. Observer records failed attempt + succeeded retry, and QuotaGuard gets distinct idempotency keys
    quota_keys: list[str] = []

    class _RecordingQuota:
        def check_and_reserve(self, *, tenant_id, run_id, agent_name, idempotency_key=None):
            quota_keys.append(str(idempotency_key))

    attempts = {"n": 0}

    class _Usage:
        prompt_token_count = 50
        candidates_token_count = 25
        thoughts_token_count = 0

    class _FlakyClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise RuntimeError("transient 503")
                return type("R", (), {"text": '{"answer":"ok"}', "usage_metadata": _Usage()})()

    observed = []
    provider = VertexAIGeminiProvider(
        config=VertexProviderConfig(
            max_retries=2, base_backoff_seconds=0.0, kill_switch_override=False
        ),
        client_factory=lambda _p, _l: _FlakyClient(),
        sleep_fn=lambda _s: None,
        quota_guard=_RecordingQuota(),
        attempt_observer=observed.append,
    )
    res = provider.generate_structured(
        system_prompt="sys",
        user_prompt="usr",
        response_schema=_EchoModel,
        context=_ctx(),
    )
    assert res.parsed.answer == "ok"
    assert len(observed) == 2
    assert observed[0].success is False and observed[0].error_code == "PROVIDER_FAILED"
    assert observed[1].success is True
    assert len(quota_keys) == 2 and quota_keys[0] != quota_keys[1]

    # 2. If attempt_observer fails to persist telemetry, provider raises QuotaExceededError
    # and MUST NOT make another paid model call!
    paid_calls = {"n": 0}

    class _SinglePaidClient:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                paid_calls["n"] += 1
                return type("R", (), {"text": '{"answer":"paid"}', "usage_metadata": _Usage()})()

    def _failing_observer(_telemetry):
        raise RuntimeError("Firestore write failed")

    provider_fail_obs = VertexAIGeminiProvider(
        config=VertexProviderConfig(
            max_retries=2, base_backoff_seconds=0.0, kill_switch_override=False
        ),
        client_factory=lambda _p, _l: _SinglePaidClient(),
        attempt_observer=_failing_observer,
    )
    with pytest.raises(QuotaExceededError, match="Usage recording failed closed"):
        provider_fail_obs.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            response_schema=_EchoModel,
            context=_ctx(),
        )
    assert paid_calls["n"] == 1
