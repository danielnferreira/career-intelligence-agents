# Security & Privacy Architecture

This project is designed with **security, FinOps guardrails, and LGPD privacy-by-design** as non-negotiable invariants across every layer.

## Core Security Controls

1. **Tenant Isolation & Authentication**
   - Every user-facing GraphQL and REST request requires a verified Firebase Auth JWT (`Authorization: Bearer <token>`).
   - `tenant_id` and `user_id` are derived exclusively from the verified token — never from client payloads or query parameters.
   - Internal worker endpoints (`/internal/work/*`, `/internal/privacy/*`) require both a verified Google OIDC service-account token and a short-lived HMAC-signed work capability ticket scoped to a single run and tenant.

2. **Private Worker & Least-Privilege IAM**
   - The AI worker service runs with internal-only ingress (`--ingress=internal`, `--no-allow-unauthenticated`) and receives jobs exclusively from Cloud Tasks.
   - All GCP service accounts follow least-privilege IAM and authenticate via Workload Identity / Application Default Credentials (ADC) — zero static JSON key files.
   - Secrets (such as HMAC signing keys) are stored exclusively in Google Cloud Secret Manager.

3. **Zero-Hallucination & Manual-Only Product Invariants**
   - Automated job application submission is strictly forbidden; all submissions require explicit manual confirmation.
   - LinkedIn is excluded from automated discovery at both domain-policy and URL-validator levels.
   - Every tailored CV claim must cite verified `[EV-xxx]` excerpts anchored in the immutable `SHA-256` base CV and pass blocking Fact QA, Visual QA, and human approval gates before download.

4. **Untrusted Input Hardening**
   - External job descriptions and uploaded PDFs are treated strictly as untrusted data with prompt-injection sanitization.
   - Job URL fetching enforces strict HTTPS-only SSRF protection (blocking private/metadata IP ranges, DNS rebinding, and oversized responses).
   - Base PDF ingestion validates MIME/magic bytes, enforces size caps, and runs inside a `seccomp`-isolated worker process on Linux.

5. **AI FinOps & Abuse Prevention**
   - Atomic Firestore transactions enforce per-tenant and global daily limits on LLM calls, reserved tokens, and estimated USD cost.
   - A fail-closed runtime kill-switch (`config/ai_control`) can immediately pause all AI execution across instances.

6. **LGPD Privacy & Data Lifecycle**
   - Configurable data retention policies (`30–1095` days).
   - Asynchronous, authenticated data export and confirmed cascade erasure across Firestore, Cloud Storage, and Firebase Auth.

## Public Repository Hygiene

- No production URLs, Cloud Run endpoints, GCP project IDs/numbers, API keys, `.env` files, or personal resume PDFs are committed to this repository.
