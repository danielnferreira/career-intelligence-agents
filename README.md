<div align="center">

# Career Intelligence Agents (`Agentes de Vagas`)

**Multi-Agent Career Intelligence SaaS — Evidence-Grounded Matching, Zero-Hallucination CV Tailoring & FinOps-Controlled AI Pipelines**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![SvelteKit 5](https://img.shields.io/badge/SvelteKit-5-FF3E00?style=for-the-badge&logo=svelte&logoColor=white)](https://kit.svelte.dev/)
[![FastAPI + GraphQL](https://img.shields.io/badge/FastAPI-GraphQL-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-1C3C3C?style=for-the-badge)](https://www.langchain.com/langgraph)
[![Vertex AI Gemini](https://img.shields.io/badge/Vertex%20AI-Gemini%203-4285F4?style=for-the-badge&logo=googlecloud&logoColor=white)](https://cloud.google.com/vertex-ai)
[![WCAG 2.2 AA](https://img.shields.io/badge/Accessibility-WCAG%202.2%20AA-2E7D32?style=for-the-badge)](https://www.w3.org/WAI/standards-guidelines/wcag/)
[![Tests](https://img.shields.io/badge/Automated%20Tests-212%2B%20Passing-success?style=for-the-badge)](#local-development--testing)

</div>

> **Code-only public release**: Contains source code, typed GraphQL/Pydantic contracts, LangGraph agent workflows, document QA engine, infrastructure-as-code templates, and automated tests. No production URLs, credentials, secrets, or personal resume files are included.

---

## Interface Preview (Synthetic Demo Data)

<table>
  <tr>
    <td width="50%">
      <strong>Executive Dashboard</strong><br/>
      <img src="docs/assets/dashboard-preview.png" alt="Executive Dashboard Preview (Synthetic Data)" />
    </td>
    <td width="50%">
      <strong>Opportunities &amp; AI Evidence Inspector</strong><br/>
      <img src="docs/assets/opportunities-preview.png" alt="Opportunities and AI Evidence Inspector Preview (Synthetic Data)" />
    </td>
  </tr>
</table>

---

## System Architecture

```mermaid
flowchart LR
    User["Candidate Browser (PT-BR / EN, Light / Dark)"]
    Web["Web Portal (SvelteKit 5 + Svelte 5 Runes + Tailwind)"]
    API["Core API (FastAPI + Strawberry GraphQL + PDF Sandbox)"]
    Tasks["Cloud Tasks (Bounded Concurrency + Retries)"]
    Worker["Private Agents Worker (Cloud Run Internal)"]
    Vertex["Vertex AI (Gemini 3 Flash / 3.1 Pro via ADC)"]
    Sources["Authorized Job APIs (Greenhouse, Lever, Jobicy, Remotive)"]
    DocEngine["Document Engine (ReportLab + PyMuPDF + Visual/Text QA)"]
    DB[("Firestore Native (Tenant-Isolated)")]
    GCS[("Private Cloud Storage (Immutable Base CVs & Tailored PDFs)")]

    User -->|Firebase Auth JWT| Web
    Web -->|GraphQL / REST| API
    API -->|Durable Outbox| Tasks
    Tasks -->|OIDC + HMAC Ticket| Worker
    Worker --> Sources
    Worker --> Vertex
    Worker --> DocEngine
    Worker -->|Scoped Callbacks| API
    API --> DB
    API --> GCS
```

---

## Zero-Hallucination CV Tailoring Workflow (LangGraph)

Every tailored resume is strictly grounded in immutable base CVs (`SHA-256` verified) and blocked from download until passing deterministic **Fact QA**, **Visual/Text QA**, and **Human Approval**:

```mermaid
flowchart LR
    Base["Immutable Base CV (PT / EN, SHA-256)"] --> Ev["Evidence Extraction ([EV-xxx] Excerpts)"]
    Ev --> Match["Job Intelligence + Matching & Gap Agent (Gemini Flash)"]
    Match --> Arch["CV Architect Agent (Gemini Pro)"]
    Arch --> ATS["ATS Optimizer (Evidence-Backed Keywords Only)"]
    ATS --> FactQA{"Fact QA Gate"}
    FactQA -->|Fail: Unverified Claim| Arch
    FactQA -->|Pass| Render["PDF Renderer (4-Page Layout Preserved)"]
    Render --> VisualQA{"Visual & Selectable-Text QA"}
    VisualQA -->|Fail: Overflow / Corrupt Text| Arch
    VisualQA -->|Pass| Human["Human Review & Explicit Approval (CV Studio)"]
    Human --> Download["Exact-Filename Download (No Overwrite)"]
```

---

## Application Modules (12 Screens)

| Module | Route | Capabilities |
|---|---|---|
| **Executive Dashboard** | `/` | Real-time funnel KPIs, priority high-fit opportunities, active agent status, and quick actions |
| **Opportunities** | `/opportunities` | Multi-source authorized discovery (Brazil-first + Remote/Hybrid/On-site), active verification, direct source link, and Master-Detail AI inspector |
| **Opportunity Detail** | `/opportunities/[id]` | Full sanitized JD, AI analytical summary, requirement breakdown, cited `[EV-xxx]` evidences, and gap list |
| **Application Kanban** | `/kanban` | 10-stage manual-only pipeline (`DISCOVERED` → `OFFER` / `ARCHIVED`) with mandatory user confirmation modal |
| **Profile & Evidences** | `/profile` | Immutable `PT`/`EN` base CV vault (`SHA-256`) and verifiable `[EV-xxx]` evidence citations |
| **CV Studio** | `/cv-studio` | 3-pane workbench: Base CV, side-by-side inline diff with evidence citations, blocking Fact/Visual QA gates, PDF preview, and approval |
| **Resume Library** | `/resumes` | Versioned history of tailored PDFs preserving exact official filenames via `Content-Disposition` |
| **Agent Operations** | `/agents` | LangGraph DAG node status, latencies, token usage, sanitized execution logs, cancel & checkpoint retry |
| **Market Intelligence** | `/market` | Live skill demand vs. candidate evidence coverage, work-mode breakdown, salary disclosure transparency, and source health |
| **AI Usage & FinOps** | `/ai-usage` | Token & estimated USD breakdown by model and agent, daily quota status (`OK`/`WARNING`/`EXCEEDED`), and kill-switch visibility |
| **Settings & LGPD** | `/settings` | Search preferences, retention policy (`30–1095` days), async data export, and confirmed cascade account erasure |
| **Onboarding & Auth** | `/onboarding` | Persistent Google Sign-In (Firebase Auth), LGPD consent, base CV upload, and initial criteria setup |

---

## Key Engineering & Security Guarantees

- **Zero Auto-Apply**: The platform never submits applications or fills external forms automatically; every submission is explicitly confirmed by the user.
- **LinkedIn Excluded from Automation**: Automated discovery uses only authorized public ATS/job APIs (`Greenhouse`, `Lever`, `Jobicy`, `Remotive`) with SSRF protection and live URL status verification.
- **Durable FinOps Guardrails**: Atomic per-tenant and global AI token/cost/call reservations, automatic unused-reservation refund on clean completion, Cloud Tasks bounded concurrency, and fail-closed runtime kill-switch (`config/ai_control`).
- **Defense-in-Depth**: Tenant isolation derived exclusively from verified Firebase Auth JWTs, worker OIDC + scoped HMAC capability tickets, sandboxed PDF parsing (`seccomp` on Linux), strict Pydantic v2 contracts, and zero PII/secrets in Git or logs. See [SECURITY.md](./SECURITY.md) for details.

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
  gcp/                # Reproducible GCP bootstrap & Cloud Run deployment scripts + Firestore security rules
docs/
  ci-example/         # Sample GitHub Actions CI workflow for backend & integration tests
tests/
  backend/            # API, security, quota, portal, and contract tests (66 tests)
  integration/        # Firestore emulator integration tests
```

---

## Local Development & Testing

### Prerequisites
- **Python 3.12+** with [`uv`](https://docs.astral.sh/uv/)
- **Node.js 22+** with `pnpm` 10+
- *(Optional)* Google Cloud SDK (`gcloud`) + Firestore Emulator for integration tests

### 1. Environment Setup
Copy `.env.example` to `.env` and configure your own local or GCP project values (never commit `.env`):

```bash
cp .env.example .env
```

### 2. Run Automated Test Suites

```bash
# Backend API, security, quotas, portal & contract tests (66 tests)
uv sync
uv run python -m pytest tests/backend -q

# LangGraph agents, Fact QA & prompt-injection defense (28 tests)
cd services/agents && uv run python -m pytest tests -q

# Authorized job discovery adapters, SSRF guard & verification (81 tests)
cd services/agents/discovery && uv run python -m pytest tests -m "not live" -q

# Document renderer, layout preservation & Visual/Text QA (13 tests)
cd services/documents && uv run python -m pytest tests -q

# Worker orchestration, durability & checkpoint recovery (14 tests)
cd services/worker && uv run python -m pytest tests -q

# Frontend type-check, unit tests & production build (10 unit tests + 42 E2E/Axe specs)
cd apps/web
pnpm install
pnpm check && pnpm test && pnpm build
```

---

## License

All rights reserved. Provided for portfolio inspection and technical evaluation.
