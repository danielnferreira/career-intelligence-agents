# Operational runbook

## Local backend

Follow README. Set PYTHONPATH to the absolute `apps/api/src` path on Windows.
If a shim executable is blocked by App Control, invoke `uv run python -m pytest` instead of `pytest`.
Use an explicitly verified installed Python 3.12 with `uv sync --python <path>`.

## Private source inspection

Set `AV_RESUME_PT_PATH`, `AV_RESUME_EN_PATH`, `AV_PRIVATE_INSPECTION_DIR` only in your local shell.
Run `uv run scripts/inspect_local_resumes.py`. It prints only hash/size/MIME/page count and stores
the extracted content outside the repo. Never attach private output to PRs or CI logs.
This is local validation, not a completed cloud upload. Use authenticated PDF endpoint to import.

## GCP preflight

Every command must include the official project and, where needed, billing-project flag.
Do not change global configuration shared with other projects or modify billing accounts.
Verify billing, trial credit amount/expiry/eligibility, quotas, locations and available Vertex models
before provisioning billable runtime resources. CLI billingEnabled is not proof of credit balance.
Credit balance/expiry require the billing console or authorized billing data; they remain unverified.

2026-11-25 observation: project ACTIVE; matching project number; billingEnabled true; billing account
open. Enabled Resource Manager and Cloud Billing administrative APIs for read validation.
Firestore database list and GCS bucket list both returned empty. No runtime resources deployed.
Local Docker daemon was unavailable, so the container build/smoke must be executed in CI.

## Before enabling workloads

Antigravity provisions private bucket with uniform access/public-access prevention, Firestore in
reviewed location, Firebase Auth, dedicated least-privilege API/worker accounts, Secret Manager,
Cloud Tasks/Scheduler, Vertex model access, WIF CI, restricted ingress and budget alerts.
Never grant API users direct Firestore/GCS access. API service account must use ADC; no key files.
Protect namespaces through separate service identities and resource policies before production.
Keep `AV_KILL_SWITCH=true` until real worker integration, quotas and budget safeguards are tested.

## Failure handling

Use bounded X-Correlation-ID to identify a request; never log bearer tokens, PDF text or job bodies.
Queued runs stay queued until dispatcher exists. Running cancellation means cancel_requested, not
proof of process termination. Worker must acknowledge cancellation and avoid late writes.
Retries cap at 3 attempts; backoff/lease/dead-letter execution is pending in worker implementation.
Missing bucket configuration returns 503. Invalid PDFs return 422. Version conflicts require
reloading state. Never retry with a new idempotency key to hide an uncertain prior operation.

## Release / rollback

No deploy workflow is enabled. Require independent review and all mandatory checks, real auth and
cloud smoke, frontend E2E, PDF factual/visual QA, cost controls, retention/export/deletion and OS
parser sandbox. Deploy an immutable image digest to staging first. Antigravity owns revision
deployment and rollback. Preserve previous Cloud Run revision and storage generations; route
traffic back on failed smoke. Do not delete Firestore or original objects to roll back code.

## Retention and privacy

Retention/export/erase execution is pending and is a release gate. A deleteData queued request is
not evidence of erasure. Support verified human handling until the worker is complete. Do not claim
LGPD/GDPR certification or complete compliance without an appropriate legal/privacy assessment.
