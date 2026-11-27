# Career Intelligence Agents (`Agentes de Vagas`)

Multi-agent Career Intelligence SaaS built with **SvelteKit 5**, **FastAPI + Strawberry GraphQL**, **LangGraph + Vertex AI Gemini**, and **Google Cloud** (`Cloud Run`, `Cloud Tasks`, `Firestore`, `Cloud Storage`, `Firebase Auth`).

> **Code-only public repository**: This repository contains only source code, schemas, infrastructure-as-code templates, and automated tests. No production URLs, credentials, secrets, or personal resume files are included.

---

## Core Architecture & Engineering Principles

- **Multi-Source Authorized Job Discovery**: Pulls active openings from authorized public job APIs (Greenhouse, Lever, Jobicy, Remotive) with SSRF protection, active URL verification, deduplication, Brazil-first work-eligibility filtering, and explicit work-mode classification (`Remote`, `Hybrid`, `On-site`). LinkedIn is strictly excluded from automated searches.
- **Evidence-Grounded Fit Scoring**: Evaluates job requirements against verified excerpts extracted from immutable base resumes (`PT` & `EN`) stored with SHA-256 integrity checks. Produces transparent fit scores, confidence intervals, requirement-level rationales, and gap analysis via Vertex AI Gemini (`gemini-3-flash-preview` / `gemini-3.1-pro-preview`).
- **Zero-Hallucination Tailored CV Pipeline**: LangGraph state machine (`CV Architect` → `ATS Optimizer` → `Fact QA` → `PDF Renderer` → `Visual & Selectable-Text QA`) with blocking pass/fail gates, side-by-side inline diff review, and mandatory human approval before download.
- **Manual-Only Applications (10-Stage Kanban)**: Tracks applications from `DISCOVERED` through `OFFER` / `ARCHIVED`, requiring explicit manual user confirmation for submissions — **never auto-applies**.
- **Security, FinOps & LGPD by Design**:
  - Tenant isolation derived strictly from verified Firebase Auth JWTs; internal worker callbacks authenticated via OIDC + short-lived HMAC work tickets.
  - Durable per-tenant and global AI token/cost/call quotas, runtime kill-switch (`config/ai_control`), and Cloud Tasks bounded concurrency.
  - Sandboxed PDF ingestion, strict Pydantic v2 contracts, WCAG 2.2 AA accessible UI (`PT-BR` / `EN`, Light / Dark), and asynchronous LGPD data export & cascade erasure workflows.

---

## Monorepo Structure

```text
apps/
  web/                # SvelteKit 5 + Svelte 5 runes + Tailwind CSS + GraphQL client + Playwright/Axe E2E
  api/                # FastAPI + Strawberry GraphQL API, Firestore repository, GCS storage, Cloud Tasks dispatch
services/
  agents/             # LangGraph workflows, Vertex AI Gemini provider, Pydantic v2 schemas, discovery adapters
  documents/          # Immutable PDF model, ReportLab/PyMuPDF renderer, Visual & Selectable-Text QA
  worker/             # Private Cloud Run worker handling discovery, matching, CV tailoring, and privacy jobs
packages/
  contracts/          # Exported GraphQL SDL and domain JSON schemas
infra/
  gcp/                # Reproducible GCP bootstrap & Cloud Run deployment scripts + Firestore rules
tests/
  backend/            # API, security, quota, portal, and contract tests
  integration/        # Firestore emulator integration tests
```

---

## Local Development & Testing

### Prerequisites
- Python 3.12+ with [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ with `pnpm` 10+
- Optional: Google Cloud SDK (`gcloud`) + Firestore Emulator for integration tests

### Environment Configuration
Copy `.env.example` to `.env` and fill in your own local or GCP values (never commit `.env`):

```bash
cp .env.example .env
```

### Run Automated Tests

```bash
# Backend API & contracts
uv sync
uv run python -m pytest tests/backend -q

# LangGraph agents & discovery adapters
cd services/agents && uv run python -m pytest tests -q
cd services/agents/discovery && uv run python -m pytest tests -m "not live" -q

# Document pipeline & worker
cd services/documents && uv run python -m pytest tests -q
cd services/worker && uv run python -m pytest tests -q

# Frontend type-check, unit tests & production build
cd apps/web
pnpm install
pnpm check && pnpm test && pnpm build
```

---

## License

All rights reserved. Provided for portfolio inspection and technical evaluation.
