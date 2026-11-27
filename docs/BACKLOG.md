# Shared backlog

Status vocabulary: implemented-local, integration-pending, pending, blocked. Independent review is
pending on all new code. Evidence details live in handoff. IDs are stable across future issues.

| ID | Owner | Priority | Description / acceptance | Dependencies | Status | Evidence / block |
|---|---|---|---|---|---|---|
| AV-001 | Codex | P0 | Preflight, safe worktree, verify remote and original PDFs without publishing PII | none | implemented-local | Private metadata, hashes, 4 pages each |
| AV-002 | Codex | P0 | Versioned GraphQL and worker schemas + architecture/governance | AV-001 | implemented-local | Generated schemas and contract test; cross-review pending |
| AV-003 | Codex | P0 | Firebase bearer identity and tenant isolation | AV-002 | integration-pending | Local negative tests; real Firebase setup missing |
| AV-004 | Codex | P0 | Firestore transactions, audit and optimistic concurrency | AV-003 | integration-pending | Local tests; emulator/real cloud pending |
| AV-005 | Codex | P0 | Private immutable original upload and authenticated hash-checked download | AV-003 | integration-pending | PT/EN synthetic round trips; no GCS bucket |
| AV-006 | Codex | P0 | Durable workflow requests, idempotency and cancel/retry state transitions | AV-004 | integration-pending | Local tests; dispatcher absent, default kill switch |
| AV-007 | Antigravity | P0 | Provision reviewed GCP resources, IAM, auth, regions, credits/quotas and cost alerts | AV-002 | pending | Project active/billing enabled; credit unverified; database/buckets empty |
| AV-008 | Antigravity | P0 | LangGraph dispatcher, leases/checkpoints, backoff/dead-letter, cancellation, all agents | AV-006, AV-007 | pending | Consume worker schema; publish worker result contracts for cross-review |
| AV-009 | Antigravity | P0 | Svelte UX/frontend connected to bearer API, PT/EN, all requested modules | AV-002 | pending | No frontend supplied |
| AV-010 | Antigravity | P0 | Licensed source discovery, verification and dedup; real vacancy evidence, no LinkedIn | AV-008 | pending | API only stores manual description or queues URL |
| AV-011 | Shared | P0 | Evidence/requirement/match schemas, weighted versioned scores, factual QA | AV-008 | pending | No generated score or invented evidence |
| AV-012 | Antigravity | P0 | Factual CV adaptation + PT/EN four-page renderer + visual QA | AV-008, AV-011 | pending | Preserve originals and official download names |
| AV-013 | Codex | P0 | Typed domain DTOs and inputs for all entities, reviewed filters/search/order contracts | AV-002 | pending | Current Record.data and mutation JSON provisional |
| AV-014 | Codex | P0 | Version publishing, pinned snapshots/profile/evidence, approved version private downloads | AV-011, AV-012 | pending | Approval guard implemented; worker result publishing pending |
| AV-015 | Codex | P0 | Distributed quotas, auth ingress limits, sandbox/malware/decompression defenses | AV-007 | pending | Instance rate guard and subprocess timeout implemented |
| AV-016 | Shared | P0 | Retention/export/full erasure incl. blobs, backups and idempotency data | AV-004, AV-005, AV-008 | pending | deleteData request only, not execution |
| AV-017 | Codex | P0 | CI lint/types/tests/contracts/audit/secrets/build/smoke | AV-002 | blocked | Workflow prepared; GitHub credential lacks workflow scope; Docker/emulator unavailable locally |
| AV-018 | Shared | P0 | Independent review and staging E2E of all mandatory master-prompt scenarios | AV-007..AV-017 | blocked | Needs Antigravity implementation and independent reviewer |
| AV-019 | Antigravity | P0 | Reviewed staging -> production deploy and rollback evidence | AV-018 | pending | No deploy performed |
| AV-020 | Shared | P1 | Real market insights and AI usage/cost/latency/trace metrics and kill enforcement | AV-008 | pending | Empty read collections; no synthetic production metrics |
| AV-021 | Codex | P1 | Teams/membership, safe per-user download names, configurable retention and policy | AV-003 | pending | Personal tenant only today |

No row claims the complete SaaS or a production-ready feature. Operational dependencies do not
waive the original functional scope; they establish the next concrete integration work.
