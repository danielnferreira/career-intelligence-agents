# `services/agents` — AI Orchestration & LangGraph Runtime

Python 3.12+ (`uv`) orchestration runtime for **Agentes de Vagas** (Career Intelligence SaaS).

## Key Guarantees
- **Deterministic vs. LLM separation**: URL canonicalization, hashing, deduplication, closed-job detection, weighted score math, and schema validation run deterministically in Python; LLMs are invoked only for semantic extraction, tailoring, and reasoning.
- **Pluggable Vertex AI Provider (ADC)**: Uses Application Default Credentials (no hardcoded API keys or SA JSON files), configurable `VERTEX_LOCATION`, Pro vs. Flash model routing, bounded retries with exponential backoff, per-call timeouts, PII-redacted structured telemetry, and runtime `AI_KILL_SWITCH`.
- **Prompt Injection Defense**: All untrusted external JDs and raw texts are wrapped in strict data delimiters with injection pattern flagging and Pydantic v2 output validation.
- **Anti-Hallucination & Fact QA Gate**: Every `CVPatchItem` must cite verified `evidence_ids` from `ProfileEvidenceBase`. `FactQAAgent` independently verifies companies, roles, dates, metrics, technologies, and certifications, blocking generation on fabricated claims and routing uncertain cases to a Human-in-the-Loop checkpoint.
- **Manual-Only Application Invariant**: No agent submits applications or transmits candidate data to recruiters.
- **Multi-Tenant Isolation**: All workflow states and durable checkpoints (`FirestoreCheckpointer` / `MemoryCheckpointer`) are strictly scoped by `tenant_id`.

## Local Development & Tests
```bash
uv sync --extra dev --python 3.12 --python-preference only-managed
uv run pytest
```
