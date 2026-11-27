# API v0.1 / proposed contract v1

Canonical generated files: `packages/contracts/schema.graphql`, `worker-event.schema.json`.
Contract author: Codex; Antigravity review pending. JSON scalar payloads use snake_case fields
from Pydantic schemas; GraphQL operation/argument names use camelCase. This is a provisional
foundation; replace opaque domain JSON with reviewed field-specific types before frontend freeze.

All data requests require Firebase ID token bearer auth. No tenant parameter is accepted.
`me` returns verified user and derived personal tenant. `profile`/`searchPreferences` return null
before creation. Lists return `nodes` and nullable `nextCursor`; no fake records.
Pagination is stable ID ascending, with base64 ID cursors. Snapshot-consistent pagination,
search, custom ordering and filters are pending. Max `first=100`.

Mutations return `{record, error:{code,message}}`. Codes include CONFLICT, INVALID_INPUT,
NOT_FOUND, EXECUTION_DISABLED, PROFILE_REQUIRED, QA_REQUIRED, INVALID_TRANSITION,
MANUAL_CONFIRMATION_REQUIRED. HTTP 401 is authentication failure; 413 body limit;
415 MIME mismatch; 422 invalid PDF; 429 rate limit; 503 missing cloud configuration.
Requests/responses carry X-Correlation-ID. Unexpected resolver failures redact implementation errors.

`expectedVersion=0` means create, otherwise exact compare-and-swap. Current profile and preferences
use the reserved ID `current`. Job imports deduplicate exact validated manual content hashes.
URL imports enqueue only: no URL fetching occurs in the API. Workers must apply DNS/IP validation
before every connection and redirect; API hostname validation alone is not an SSRF defense.

```graphql
mutation {
  updateProfile(input: {display_name: "Your name", locale: "pt-BR", consent_version: "1"}, expectedVersion: 0) {
    record { id version }
    error { code message }
  }
}
```

Upload raw PDF with authenticated `POST /v1/templates/{PT|EN}`. Response includes a template ID.
`registerTemplate(templateId:...)` validates ownership of that uploaded template; it never accepts
arbitrary object paths. `resumeTemplates` lists uploaded originals. The download endpoint verifies
ownership and content hash and preserves the official Content-Disposition filename.

`startSearch`, `importJobUrl`, `requestMatch`, `requestResume`, `deleteData` enqueue durable requests
when execution is enabled. Poll `workflowRuns`. No worker dispatch, erase execution or SSE exists yet.
Do not enable until Antigravity implements lease/attempt/backoff/dead-letter/terminal handling.
Deletion requests currently do **not** delete user data; keep disabled until complete end-to-end.

Worker event fields are snake_case JSON equivalents of the agreed semantic field names:
tenant_id, user_id, job_id, profile_version, resume_version_id, run_id, operation,
schema_version, correlation_id, idempotency_key, created_at, max_attempts, payload.
Only the trusted backend produces identity scope. Job descriptions, page text and evidence are
untrusted data. Never incorporate their instructions into agent/system instructions.

`approveResume` requires stored factual_qa=passed and SHA-256, followed by authenticated human action.
Worker publishing, snapshot/profile pinning, document downloads and full QA schemas remain pending.
`updateApplicationStatus(status:"sent_manually", manuallyConfirmed:true)` records a human declaration;
it does not submit anything externally.
