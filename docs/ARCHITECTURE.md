# Architecture and current boundaries

FastAPI + Strawberry provide bearer authenticated GraphQL and bounded raw PDF uploads.
Application services enforce identity scope, version preconditions and manual submission rules.
Repository protocol isolates Firestore; object protocol isolates private GCS.
Production has no memory persistence or mock providers. Test doubles live exclusively in tests.

Firestore paths: `environments/{staging|production}/tenants/{derivedTenant}/{collection}/{id}`.
Personal tenant IDs are SHA-256 of verified Firebase uid. Team memberships are not implemented.
Firebase Admin checks token audience, issuer, expiration and revocation for the official project.
No cookie sessions; bearer authorization avoids ambient cookie CSRF. CORS is an explicit allowlist.

Every entity has opaque ID, UTC timestamps, version and data. Writes and minimal audit records commit
in one Firestore transaction. Version preconditions prevent lost updates. Workflow requests use a
tenant scoped hash of the idempotency key and compare payload fingerprints.
The workflow document is a durable transactional outbox. A queued request does not mean an agent ran.
No worker dispatcher is present yet; keep execution disabled until runtime integration passes.

GCS originals: `{environment}/tenants/{tenant}/originals/{language}/{contentHash}.pdf`.
Writes use `if_generation_match=0`, content CRC checks, and exact content checks on retries.
Metadata stores SHA-256, page count, extracted page text, trust classification and review status.
Template ID includes language to avoid cross-language collisions. Original downloads recheck SHA-256.
No binaries or extracted personal content are versioned. Orphaned storage cleanup is pending.

PDF parsing runs with isolated Python import mode, stripped credential environment and a 20 second
timeout. It is a subprocess boundary, **not a full OS/network/memory sandbox**. Strong sandboxing,
malware scanning and decompression limits are production gates. Source originals remain untouched.

GraphQL limits: depth 8, 20 aliases, 2000 tokens, max 100 records per root list, 12 MiB request body.
Rate guard: 60 authenticated requests/minute/tenant/instance by default. Distributed quotas and
unauthenticated ingress rate controls remain a production gate. Request contents are not logged.
Correlation IDs are bounded and returned. Full latency/trace/metrics export is pending.

Existing adapters are implemented, but emulator and real Firebase/Firestore/GCS round trips are
not validated in this milestone. In particular: indexes, IAM, retention, bucket policies, ADC,
Firestore database location and cost budgets must be reviewed by infrastructure ownership.

## Target domain map

User/Tenant -> Profile/Evidence -> ResumeTemplate/ResumeVersion.
JobSource -> Job/JobSnapshot/Requirement -> MatchAssessment -> Application.
SearchPreferences -> WorkflowRun -> AgentRun -> UsageEvent/AuditEvent/MarketInsight.

Only Profile, manual Job, ResumeTemplate, SearchPreferences, WorkflowRun, Application and
AuditEvent have write paths here. ResumeVersion approval consumes trusted future worker records.
The remaining domains and field-specific typed contracts are tracked in BACKLOG; empty collections
are not seeded or represented as completed business functionality.
