# GCP Staging Infrastructure & Operations Runbook — Agentes de Vagas

## 1. Official Target Environment
- **GCP Project ID**: `your-gcp-project-id` (Project Number: `000000000000`)
- **Billing Account**: `billingAccounts/01D335-4E9BF4-9B020D` (`BRL`, verified `open: true`, `billingEnabled: true`; never modified by scripts; Free Trial credit balance & expiration are Console-only and not verifiable via CLI).
- **Primary App & Data Region**: `southamerica-east1` (São Paulo, Brazil) — Cloud Run services/jobs, Firestore (Native), Cloud Storage, Artifact Registry, Cloud Tasks, Cloud Scheduler, Secret Manager.
- **Vertex AI Location (`VERTEX_LOCATION`)**: Decoupled from `CLOUD_RUN_REGION` via environment variable.
  - **Live Probe Results (`2026-11-26` on `your-gcp-project-id`)**:
    - `global` (`aiplatform.googleapis.com`): **`gemini-3-flash-preview`** (**HTTP 200 OK**) and **`gemini-3.1-pro-preview`** (**HTTP 200 OK**).
    - `southamerica-east1` & `us-central1` (`gemini-2.5-flash`, `gemini-3-flash-preview`) and `global` (`gemini-2.5-flash`): **HTTP 404**.
    - **Active Model Routing**: `VERTEX_LOCATION=global`, `VERTEX_PRO_MODEL=gemini-3.1-pro-preview`, `VERTEX_FLASH_MODEL=gemini-3-flash-preview` (all env-configurable with zero hardcoding).
  - **Preview Model & LGPD Residency Notice (Owner Decision)**:
    - Preview models carry no GA SLA; keep model IDs env-configurable with a fallback plan and response-schema regression tests before switching.
    - `VERTEX_LOCATION=global` routes inference outside `southamerica-east1` (LGPD Art. 33 international transfer); must be disclosed in the Privacy Notice with user consent, with Vertex prompt logging & caching disabled.

## 2. Least-Privilege Identity, WIF & IAM Model
- Human owner account (`roles/owner`) is used **strictly for one-time bootstrap**.
- Runtime services NEVER use the default Compute Engine SA and NEVER create static JSON SA keys (ADC / WIF / OIDC only).
- **GitHub Actions WIF**: Pool `github-actions-pool` + OIDC Provider `github-actions-provider` with strict attribute condition `assertion.repository=='danielnferreira/Agents-de-vagas' && assertion.repository_id=='1471889319' && assertion.repository_owner_id=='75858397' && (assertion.ref=='refs/heads/main' || assertion.ref=='refs/heads/integration/codex-antigravity')` (pins immutable numeric repo & owner IDs, blocks fork PRs and all other repos/branches). `roles/iam.workloadIdentityUser` bound ONLY on `sa-cloudbuild-deployer`.
- **GitHub Branch Protection & Environment Gate (Required)**: Because `sa-cloudbuild-deployer` has `actAs` on runtime SAs, `main` and `integration/codex-antigravity` MUST enable GitHub branch protection with required PR reviews, and the deploy workflow MUST use a protected GitHub Environment with manual approval.
- **Follow-up IAM Narrowing**:
  - `sa-privacy-job` currently uses `roles/identitytoolkit.admin` (Job-only, zero public path, zero `run.invoker`); narrow to a custom role with only `firebaseauth.users.delete` and `firebaseauth.users.get` before production.
  - Because `apps/api/src/career/routes.py` (`POST /internal/privacy/advance`) calls `Privacy.erase_identity()` (`auth.delete_user`), either grant that minimal custom role (`firebaseauth.users.delete`, `firebaseauth.users.get`) to `sa-api-runtime` or execute identity erasure exclusively via `privacy-erase-export` (`sa-privacy-job`).
  - Integrated `services/worker` calls `api` via OIDC (`sa-agent-worker` -> `AV_WORKER_EMAILS`) and Vertex AI directly without touching Firestore/GCS directly; `sa-agent-worker` does NOT need `roles/run.invoker` on `api` (public Cloud Run with `/internal/*` OIDC + HMAC capability auth), and its `datastore.user` / `storage.objectUser` bindings can be removed once confirmed unused.
  - `sa-cloudbuild-deployer` `roles/run.developer` should be narrowed per service after initial deploy.

| Service Account | Purpose | Scoped Roles |
|---|---|---|
| `sa-web-runtime` | Public Web Frontend (`apps/web`) | **Logging/trace/metrics writers ONLY** (zero data roles) |
| `sa-api-runtime` | Public API (`apps/api`) & `outbox-recovery` Job | `datastore.user`, bucket-scoped `storage.objectUser`, queue-scoped `cloudtasks.enqueuer`, `iam.serviceAccountUser` on `sa-tasks-invoker`, self-scoped `iam.serviceAccountTokenCreator` (keyless v4 GCS signed URLs via `signBlob`), secret-scoped `secretmanager.secretAccessor` on `av-work-signing-secret`, logging/trace/monitoring writers |
| `sa-agent-worker` | Private Worker (`services/worker`) | `aiplatform.user` (**worker-only**), logging/trace/monitoring writers (currently also has `datastore.user` & bucket `storage.objectUser`, removable once direct access is confirmed unused) |
| `sa-privacy-job` | LGPD Export/Erase Cloud Run Job (`scripts/execute_privacy.py`) | `datastore.user`, bucket-scoped `storage.objectUser`, `identitytoolkit.admin` (for `auth.delete_user`), `logging.logWriter` |
| `sa-tasks-invoker` | Cloud Tasks OIDC caller (`POST /` on `agents-worker`) | Service-scoped `run.invoker` on `agents-worker` only |
| `sa-scheduler-invoker` | Cloud Scheduler OIDC caller | Service-scoped `run.invoker` on `agents-worker` only |
| `sa-cloudbuild-deployer` | CI/CD deployer (GitHub WIF) | Repo-scoped `artifactregistry.writer`, `run.developer`, `logging.logWriter`, `iam.serviceAccountUser` on `sa-web-runtime`, `sa-api-runtime`, `sa-agent-worker`, `sa-privacy-job` |

## 3. Service-to-Service OIDC, Storage, Secrets & Security Controls
- **Cloud Tasks -> `agents-worker` (`POST /`)**:
  - `api` enqueues tasks to `AV_WORKER_URL=https://<worker>/` with `AV_TASKS_SERVICE_ACCOUNT=sa-tasks-invoker@...` and `AV_TASKS_AUDIENCE=https://<worker>`.
  - `agents-worker` runs with `--no-allow-unauthenticated --ingress=internal` (default; IAM `roles/run.invoker` ONLY on `sa-tasks-invoker` & `sa-scheduler-invoker`) and verifies OIDC `aud == WORKER_AUDIENCE` (`https://<worker>`) and `email == WORKER_TASKS_EMAIL` (`sa-tasks-invoker@...`).
- **`agents-worker` -> `api` (`/internal/*`)**:
  - `agents-worker` mints an ADC ID token (`sa-agent-worker@...`) for `WORKER_API_AUDIENCE=https://<api>` and attaches the opaque `X-Work-Ticket` + `X-Lease-Token`.
  - `api` verifies OIDC `aud == AV_WORKER_AUDIENCE` (`https://<api>`), `email in AV_WORKER_EMAILS` (`["sa-agent-worker@..."]`), and HMAC signature using `AV_WORK_SIGNING_SECRET`. **`agents-worker` NEVER receives `AV_WORK_SIGNING_SECRET`.**
- **Cloud Storage (`gs://your-gcp-project-id-assets`)**: Private in `southamerica-east1`, uniform bucket-level access, public access prevention enforced, versioning + `7d` soft-delete, `tmp/`-only 7d lifecycle.
- **Firestore (Native, `southamerica-east1`)**: Delete protection enabled; `infra/gcp/firestore.rules` denies all direct client reads/writes.
- **Secret Manager**: `av-work-signing-secret` (`southamerica-east1`, 0 versions). Owner populates >= 32-byte random HMAC key out-of-band before deploying `api`.
- **Identity Platform**: Uninitialized (HTTP 404). Do NOT enable sign-in providers or authorized domains until `@qa-security` & owner approve.
- **Cloud Logging**: `_Default` retention `30d` + PII/prompt exclusion filter (`exclude-pii-and-prompt-debug-logs`).

## 4. Stepped Bootstrap, Digest-Only Deploy, Paused Scheduler & Kill-Switch
> **IMPORTANT**: Billing budgets (`150BRL`, 50%/80%/100%) and `max-instances` are **advisory safeguards, NOT hard financial caps**.

- **Dry-run full bootstrap (default, zero mutations)**:
  ```bash
  python infra/gcp/bootstrap.py --dry-run
  ```
- **Deploy Cloud Run services (immutable `@sha256:` digest required; refuses `:latest`; sets kill-switch `true` on first creation and never overwrites it on redeploy)**:
  ```bash
  python infra/gcp/deploy_cloud_run.py deploy api \
    --image southamerica-east1-docker.pkg.dev/your-gcp-project-id/agentes-de-vagas/api@sha256:<64-hex> \
    --api-url https://<api-url> \
    --worker-url https://<worker-url> \
    --allowed-origins https://<web-url> \
    --dry-run

  python infra/gcp/deploy_cloud_run.py deploy agents-worker \
    --image southamerica-east1-docker.pkg.dev/your-gcp-project-id/agentes-de-vagas/agents-worker@sha256:<64-hex> \
    --api-url https://<api-url> \
    --worker-url https://<worker-url> \
    --dry-run

  python infra/gcp/deploy_cloud_run.py deploy web \
    --image southamerica-east1-docker.pkg.dev/your-gcp-project-id/agentes-de-vagas/web@sha256:<64-hex> \
    --api-url https://<api-url> \
    --dry-run
  ```
- **Pause/Resume AI & Worker Execution (`AI_KILL_SWITCH` on `agents-worker`, `AV_KILL_SWITCH` on `api`)**:
  ```bash
  python infra/gcp/deploy_cloud_run.py kill-switch on --apply
  ```
- **Rollback Cloud Run traffic to a known-good revision**:
  ```bash
  python infra/gcp/deploy_cloud_run.py rollback api --revision <PREVIOUS_REVISION> --apply
  ```
