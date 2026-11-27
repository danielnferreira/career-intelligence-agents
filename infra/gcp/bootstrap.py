#!/usr/bin/env python3
"""Idempotent, non-destructive GCP staging bootstrap script for Agentes de Vagas.

Safety invariants:
- Explicitly targets project `your-gcp-project-id` (000000000000) on every gcloud command.
- Dry-run by default (`--dry-run`); requires explicit `--apply` to mutate GCP.
- Supports stepped execution via `--only <step1,step2,...>` for auditable incremental apply.
- Zero destructive commands (no project/bucket/database/SA/secret deletions).
- Never prints tokens, credentials, or secrets.
- Creates zero static service account keys (ADC / WIF / OIDC only).
- Creates Secret Manager secret shells ONLY (zero versions, zero values).
- Grants least-privilege IAM roles scoped per resource where supported.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass

PROJECT_ID = "your-gcp-project-id"
PROJECT_NUMBER = "000000000000"
BILLING_ACCOUNT_ID = "01D335-4E9BF4-9B020D"

REGION = "southamerica-east1"
BUCKET_NAME = f"{PROJECT_ID}-assets"
AR_REPO = "agentes-de-vagas"
TASKS_QUEUE = "agent-runs"
LOG_RETENTION_DAYS = 30
BUDGET_AMOUNT_BRL = 150

GITHUB_REPO = "danielnferreira/Agents-de-vagas"
GITHUB_REPO_ID = "1471889319"
GITHUB_REPO_OWNER_ID = "75858397"
WIF_POOL_ID = "github-actions-pool"
WIF_PROVIDER_ID = "github-actions-provider"
WIF_ALLOWED_REFS = (
    "refs/heads/main",
    "refs/heads/integration/codex-antigravity",
)

SECRET_SHELLS = {
    # >= 32-byte HMAC key for apps/api worker capability tickets (AV_WORK_SIGNING_SECRET).
    # Shell only: operator adds the first secret version out-of-band before staging deploy.
    "av-work-signing-secret": ("sa-api-runtime",),
}

REQUIRED_APIS = [
    "run.googleapis.com",
    "cloudtasks.googleapis.com",
    "cloudscheduler.googleapis.com",
    "firestore.googleapis.com",
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "identitytoolkit.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
    "cloudbuild.googleapis.com",
    "billingbudgets.googleapis.com",
]

SERVICE_ACCOUNTS = {
    "sa-web-runtime": "Agentes de Vagas Web Frontend Runtime (logging-only, zero data roles)",
    "sa-api-runtime": "Agentes de Vagas API Runtime (least-privilege)",
    "sa-agent-worker": "Agentes de Vagas LangGraph/Vertex Worker (least-privilege)",
    "sa-privacy-job": "Agentes de Vagas LGPD Export/Erase Cloud Run Job SA",
    "sa-tasks-invoker": "Agentes de Vagas Cloud Tasks OIDC Invoker",
    "sa-scheduler-invoker": "Agentes de Vagas Cloud Scheduler OIDC Invoker",
    "sa-cloudbuild-deployer": "Agentes de Vagas CI/CD Cloud Run Deployer",
}

ALL_STEPS = (
    "apis",
    "sas",
    "wif",
    "bucket",
    "firestore",
    "ar",
    "tasks",
    "secrets",
    "logging",
    "budget",
)


@dataclass(frozen=True)
class CmdResult:
    returncode: int
    stdout: str
    stderr: str


def _gcloud_bin() -> str:
    for candidate in ("gcloud.cmd", "gcloud"):
        path = shutil.which(candidate)
        if path:
            return path
    raise RuntimeError("gcloud CLI not found in PATH.")


def run_gcloud(
    args: Sequence[str],
    *,
    apply: bool,
    mutating: bool,
    check: bool = True,
) -> CmdResult:
    cmd = [_gcloud_bin(), *args]
    if "--project" not in " ".join(args) and not any(a.startswith("--project=") for a in args):
        cmd.append(f"--project={PROJECT_ID}")
    if "--quiet" not in args:
        cmd.append("--quiet")

    printable = " ".join(cmd)
    if mutating and not apply:
        print(f"[DRY-RUN] {printable}")
        return CmdResult(0, "", "")

    print(f"[EXEC] {printable}")
    proc = subprocess.run(cmd, capture_output=True, text=True)  # noqa: S603
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed (exit {proc.returncode}): {printable}\n{proc.stderr.strip()}"
        )
    return CmdResult(proc.returncode, proc.stdout.strip(), proc.stderr.strip())


def sa_email(name: str) -> str:
    return f"{name}@{PROJECT_ID}.iam.gserviceaccount.com"


def verify_preflight() -> None:
    print("=== 1. Preflight Verification ===")
    proj = run_gcloud(
        [
            "projects",
            "describe",
            PROJECT_ID,
            "--format=value(projectId,projectNumber,lifecycleState)",
        ],
        apply=True,
        mutating=False,
    )
    print(f"Project verified: {proj.stdout}")

    billing = run_gcloud(
        [
            "billing",
            "projects",
            "describe",
            PROJECT_ID,
            "--format=value(billingEnabled,billingAccountName)",
        ],
        apply=True,
        mutating=False,
    )
    print(f"Billing verified: {billing.stdout}")
    if not billing.stdout.lower().startswith("true"):
        raise RuntimeError("Billing is not enabled on target project.")


def ensure_apis(apply: bool, enable_firebase: bool) -> None:
    print("\n=== 2. Required APIs ===")
    apis = list(REQUIRED_APIS)
    if enable_firebase:
        apis.append("firebase.googleapis.com")

    enabled_res = run_gcloud(
        ["services", "list", "--enabled", "--format=value(config.name)"],
        apply=True,
        mutating=False,
    )
    enabled = set(enabled_res.stdout.splitlines())
    missing = [api for api in apis if api not in enabled]
    if not missing:
        print("All required APIs are already enabled.")
        return
    print(f"Missing APIs ({len(missing)}): {', '.join(missing)}")
    run_gcloud(["services", "enable", *missing], apply=apply, mutating=True)


def ensure_service_accounts(apply: bool) -> None:
    print("\n=== 3. Dedicated Least-Privilege Service Accounts (Zero Keys) ===")
    existing_res = run_gcloud(
        ["iam", "service-accounts", "list", "--format=value(email)"],
        apply=True,
        mutating=False,
    )
    existing = set(existing_res.stdout.splitlines())

    for name, display_name in SERVICE_ACCOUNTS.items():
        email = sa_email(name)
        if email in existing:
            print(f"Exists: {email}")
        else:
            run_gcloud(
                [
                    "iam",
                    "service-accounts",
                    "create",
                    name,
                    f"--display-name={display_name}",
                ],
                apply=apply,
                mutating=True,
            )

    # Project-level minimal roles (only roles that cannot be scoped to a single resource).
    # Resource-scoped roles are bound directly on their respective resources:
    # - roles/storage.objectUser -> GCS bucket only (ensure_gcs_bucket)
    # - roles/artifactregistry.writer -> Artifact Registry repo only (ensure_artifact_registry)
    # - roles/cloudtasks.enqueuer -> Cloud Tasks queue only (ensure_cloud_tasks)
    # - roles/secretmanager.secretAccessor -> specific secret shell only (ensure_secret_shells)
    # - roles/run.invoker -> specific Cloud Run service only (deploy_cloud_run.py)
    # Never grant roles/owner or roles/editor to runtime service accounts.
    project_bindings = [
        ("sa-web-runtime", "roles/logging.logWriter"),
        ("sa-web-runtime", "roles/cloudtrace.agent"),
        ("sa-web-runtime", "roles/monitoring.metricWriter"),
        ("sa-api-runtime", "roles/datastore.user"),
        ("sa-api-runtime", "roles/logging.logWriter"),
        ("sa-api-runtime", "roles/cloudtrace.agent"),
        ("sa-api-runtime", "roles/monitoring.metricWriter"),
        ("sa-agent-worker", "roles/datastore.user"),
        ("sa-agent-worker", "roles/aiplatform.user"),  # Worker-only Vertex AI access
        ("sa-agent-worker", "roles/logging.logWriter"),
        ("sa-agent-worker", "roles/cloudtrace.agent"),
        ("sa-agent-worker", "roles/monitoring.metricWriter"),
        # Privacy job deletes user identity (scripts/execute_privacy.py); kept OFF sa-api-runtime
        ("sa-privacy-job", "roles/datastore.user"),
        ("sa-privacy-job", "roles/identitytoolkit.admin"),
        ("sa-privacy-job", "roles/logging.logWriter"),
        ("sa-cloudbuild-deployer", "roles/run.developer"),
        ("sa-cloudbuild-deployer", "roles/logging.logWriter"),
    ]
    for sa_name, role in project_bindings:
        run_gcloud(
            [
                "projects",
                "add-iam-policy-binding",
                PROJECT_ID,
                f"--member=serviceAccount:{sa_email(sa_name)}",
                f"--role={role}",
                "--condition=None",
            ],
            apply=apply,
            mutating=True,
        )

    # Scoped Service Account impersonation (actAs) bindings
    sa_act_as_bindings = [
        # API runtime needs actAs on sa-tasks-invoker to enqueue OIDC-authenticated Cloud Tasks
        ("sa-tasks-invoker", "sa-api-runtime"),
        # Deployer needs actAs on runtime/job SAs to deploy Cloud Run services & jobs
        ("sa-web-runtime", "sa-cloudbuild-deployer"),
        ("sa-api-runtime", "sa-cloudbuild-deployer"),
        ("sa-agent-worker", "sa-cloudbuild-deployer"),
        ("sa-privacy-job", "sa-cloudbuild-deployer"),
    ]
    for target_sa, actor_sa in sa_act_as_bindings:
        run_gcloud(
            [
                "iam",
                "service-accounts",
                "add-iam-policy-binding",
                sa_email(target_sa),
                f"--member=serviceAccount:{sa_email(actor_sa)}",
                "--role=roles/iam.serviceAccountUser",
            ],
            apply=apply,
            mutating=True,
        )

    # Self-scoped TokenCreator on sa-api-runtime ONLY (not project-wide) to enable
    # keyless v4 GCS signed URLs on Cloud Run via IAM Credentials signBlob (ADC).
    run_gcloud(
        [
            "iam",
            "service-accounts",
            "add-iam-policy-binding",
            sa_email("sa-api-runtime"),
            f"--member=serviceAccount:{sa_email('sa-api-runtime')}",
            "--role=roles/iam.serviceAccountTokenCreator",
        ],
        apply=apply,
        mutating=True,
    )


def ensure_wif_github(apply: bool) -> None:
    print(
        "\n=== 4. Workload Identity Federation for GitHub Actions (Repo & Ref Pinned, Zero Keys) ==="
    )
    pool_exists = run_gcloud(
        [
            "iam",
            "workload-identity-pools",
            "describe",
            WIF_POOL_ID,
            "--location=global",
            "--format=value(name)",
        ],
        apply=True,
        mutating=False,
        check=False,
    )
    if pool_exists.returncode == 0 and WIF_POOL_ID in pool_exists.stdout:
        print(f"Exists: WIF Pool {WIF_POOL_ID}")
    else:
        run_gcloud(
            [
                "iam",
                "workload-identity-pools",
                "create",
                WIF_POOL_ID,
                "--location=global",
                "--display-name=GitHub Actions Pool",
            ],
            apply=apply,
            mutating=True,
        )

    ref_clause = " || ".join(f"assertion.ref=='{r}'" for r in WIF_ALLOWED_REFS)
    attr_condition = (
        f"assertion.repository=='{GITHUB_REPO}' && "
        f"assertion.repository_id=='{GITHUB_REPO_ID}' && "
        f"assertion.repository_owner_id=='{GITHUB_REPO_OWNER_ID}' && "
        f"({ref_clause})"
    )
    attr_mapping = (
        "google.subject=assertion.sub,"
        "attribute.actor=assertion.actor,"
        "attribute.repository=assertion.repository,"
        "attribute.repository_id=assertion.repository_id,"
        "attribute.repository_owner_id=assertion.repository_owner_id,"
        "attribute.ref=assertion.ref"
    )

    provider_exists = run_gcloud(
        [
            "iam",
            "workload-identity-pools",
            "providers",
            "describe",
            WIF_PROVIDER_ID,
            f"--workload-identity-pool={WIF_POOL_ID}",
            "--location=global",
            "--format=value(name)",
        ],
        apply=True,
        mutating=False,
        check=False,
    )
    provider_action = (
        "update-oidc"
        if (provider_exists.returncode == 0 and WIF_PROVIDER_ID in provider_exists.stdout)
        else "create-oidc"
    )
    run_gcloud(
        [
            "iam",
            "workload-identity-pools",
            "providers",
            provider_action,
            WIF_PROVIDER_ID,
            f"--workload-identity-pool={WIF_POOL_ID}",
            "--location=global",
            "--display-name=GitHub OIDC Provider",
            "--issuer-uri=https://token.actions.githubusercontent.com",
            f"--attribute-mapping={attr_mapping}",
            f"--attribute-condition={attr_condition}",
        ],
        apply=apply,
        mutating=True,
    )

    # Bind workloadIdentityUser ONLY to sa-cloudbuild-deployer for this exact repository
    principal_set = (
        f"principalSet://iam.googleapis.com/projects/{PROJECT_NUMBER}"
        f"/locations/global/workloadIdentityPools/{WIF_POOL_ID}"
        f"/attribute.repository/{GITHUB_REPO}"
    )
    run_gcloud(
        [
            "iam",
            "service-accounts",
            "add-iam-policy-binding",
            sa_email("sa-cloudbuild-deployer"),
            f"--member={principal_set}",
            "--role=roles/iam.workloadIdentityUser",
        ],
        apply=apply,
        mutating=True,
    )


def ensure_gcs_bucket(apply: bool, soft_delete_duration: str) -> None:
    print(
        "\n=== 5. Private GCS Bucket (Uniform Access, Public Prevention, Versioning, Soft-Delete) ==="
    )
    bucket_uri = f"gs://{BUCKET_NAME}"
    exists = run_gcloud(
        ["storage", "buckets", "describe", bucket_uri, "--format=value(name)"],
        apply=True,
        mutating=False,
        check=False,
    )
    if exists.returncode == 0 and exists.stdout == BUCKET_NAME:
        print(f"Exists: {bucket_uri}")
    else:
        run_gcloud(
            [
                "storage",
                "buckets",
                "create",
                bucket_uri,
                f"--location={REGION}",
                "--default-storage-class=STANDARD",
                "--uniform-bucket-level-access",
                "--public-access-prevention",
            ],
            apply=apply,
            mutating=True,
        )

    # Enforce versioning + configurable soft-delete (7d default or 0s if owner chooses immediate LGPD purge)
    run_gcloud(
        [
            "storage",
            "buckets",
            "update",
            bucket_uri,
            "--uniform-bucket-level-access",
            "--public-access-prevention",
            "--versioning",
            f"--soft-delete-duration={soft_delete_duration}",
        ],
        apply=apply,
        mutating=True,
    )

    # Lifecycle rule ONLY for tmp/ prefix (never touches users/*/base-cvs or tenants/ objects)
    lifecycle = {
        "rule": [
            {
                "action": {"type": "Delete"},
                "condition": {"age": 7, "matchesPrefix": ["tmp/"]},
            }
        ]
    }
    if apply:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(lifecycle, tf)
            tf_path = tf.name
        try:
            run_gcloud(
                ["storage", "buckets", "update", bucket_uri, f"--lifecycle-file={tf_path}"],
                apply=True,
                mutating=True,
            )
        finally:
            os.remove(tf_path)
    else:
        print(
            f"[DRY-RUN] gcloud storage buckets update {bucket_uri} --lifecycle-file=<tmp-7d-rule.json> --project={PROJECT_ID} --quiet"
        )

    # Bucket-scoped IAM (only api-runtime, agent-worker, and privacy-job; NEVER web-runtime)
    for sa_name in ("sa-api-runtime", "sa-agent-worker", "sa-privacy-job"):
        run_gcloud(
            [
                "storage",
                "buckets",
                "add-iam-policy-binding",
                bucket_uri,
                f"--member=serviceAccount:{sa_email(sa_name)}",
                "--role=roles/storage.objectUser",
            ],
            apply=apply,
            mutating=True,
        )


def ensure_firestore(apply: bool) -> None:
    print("\n=== 6. Firestore Native Database (southamerica-east1, Delete Protection) ===")
    existing = run_gcloud(
        ["firestore", "databases", "list", "--format=value(name)"],
        apply=True,
        mutating=False,
        check=False,
    )
    if "(default)" in existing.stdout:
        print("Exists: Firestore (default) database")
        run_gcloud(
            ["firestore", "databases", "update", "--database=(default)", "--delete-protection"],
            apply=apply,
            mutating=True,
        )
    else:
        run_gcloud(
            [
                "firestore",
                "databases",
                "create",
                "--database=(default)",
                f"--location={REGION}",
                "--type=firestore-native",
                "--delete-protection",
            ],
            apply=apply,
            mutating=True,
        )


def ensure_artifact_registry(apply: bool) -> None:
    print("\n=== 7. Private Artifact Registry Repository ===")
    existing = run_gcloud(
        [
            "artifacts",
            "repositories",
            "describe",
            AR_REPO,
            f"--location={REGION}",
            "--format=value(name)",
        ],
        apply=True,
        mutating=False,
        check=False,
    )
    if existing.returncode == 0 and AR_REPO in existing.stdout:
        print(f"Exists: Artifact Registry repo {AR_REPO} ({REGION})")
    else:
        run_gcloud(
            [
                "artifacts",
                "repositories",
                "create",
                AR_REPO,
                "--repository-format=docker",
                f"--location={REGION}",
                "--description=Private container images for Agentes de Vagas",
            ],
            apply=apply,
            mutating=True,
        )

    # Repo-scoped writer for CI/CD deployer only
    run_gcloud(
        [
            "artifacts",
            "repositories",
            "add-iam-policy-binding",
            AR_REPO,
            f"--location={REGION}",
            f"--member=serviceAccount:{sa_email('sa-cloudbuild-deployer')}",
            "--role=roles/artifactregistry.writer",
        ],
        apply=apply,
        mutating=True,
    )


def ensure_cloud_tasks(apply: bool) -> None:
    print("\n=== 8. Cloud Tasks Queue (Bounded Retries & Rate Limits) ===")
    existing = run_gcloud(
        [
            "tasks",
            "queues",
            "describe",
            TASKS_QUEUE,
            f"--location={REGION}",
            "--format=value(name)",
        ],
        apply=True,
        mutating=False,
        check=False,
    )
    queue_flags = [
        f"--location={REGION}",
        "--max-attempts=3",
        "--min-backoff=10s",
        "--max-backoff=120s",
        "--max-dispatches-per-second=5",
        "--max-concurrent-dispatches=10",
    ]
    if existing.returncode == 0 and TASKS_QUEUE in existing.stdout:
        print(f"Exists: Cloud Tasks queue {TASKS_QUEUE} ({REGION})")
        run_gcloud(
            ["tasks", "queues", "update", TASKS_QUEUE, *queue_flags], apply=apply, mutating=True
        )
    else:
        run_gcloud(
            ["tasks", "queues", "create", TASKS_QUEUE, *queue_flags], apply=apply, mutating=True
        )

    # Queue-scoped enqueuer for API runtime only
    run_gcloud(
        [
            "tasks",
            "queues",
            "add-iam-policy-binding",
            TASKS_QUEUE,
            f"--location={REGION}",
            f"--member=serviceAccount:{sa_email('sa-api-runtime')}",
            "--role=roles/cloudtasks.enqueuer",
        ],
        apply=apply,
        mutating=True,
    )


def ensure_secret_shells(apply: bool) -> None:
    print("\n=== 9. Secret Manager Secret Shells (Zero Versions, Zero Values) ===")
    existing_res = run_gcloud(
        ["secrets", "list", "--format=value(name)"],
        apply=True,
        mutating=False,
        check=False,
    )
    existing = {line.rsplit("/", 1)[-1] for line in existing_res.stdout.splitlines() if line}

    for secret_name, accessor_sas in SECRET_SHELLS.items():
        if secret_name in existing:
            print(f"Exists: Secret shell {secret_name}")
        else:
            run_gcloud(
                [
                    "secrets",
                    "create",
                    secret_name,
                    "--replication-policy=user-managed",
                    f"--locations={REGION}",
                ],
                apply=apply,
                mutating=True,
            )
        for sa_name in accessor_sas:
            run_gcloud(
                [
                    "secrets",
                    "add-iam-policy-binding",
                    secret_name,
                    f"--member=serviceAccount:{sa_email(sa_name)}",
                    "--role=roles/secretmanager.secretAccessor",
                ],
                apply=apply,
                mutating=True,
            )


def ensure_logging_guardrails(apply: bool) -> None:
    print("\n=== 10. Cloud Logging Retention & PII Exclusion ===")
    run_gcloud(
        [
            "logging",
            "buckets",
            "update",
            "_Default",
            "--location=global",
            f"--retention-days={LOG_RETENTION_DAYS}",
        ],
        apply=apply,
        mutating=True,
    )

    excl_name = "exclude-pii-and-prompt-debug-logs"
    excl_filter = (
        'jsonPayload.contains_pii=true OR jsonPayload.prompt_payload:* OR labels.data_class="pii"'
    )
    existing = run_gcloud(
        ["logging", "sinks", "describe", "_Default", "--format=value(exclusions.name)"],
        apply=True,
        mutating=False,
        check=False,
    )
    if excl_name in existing.stdout:
        print(f"Exists: Logging exclusion {excl_name}")
    else:
        run_gcloud(
            [
                "logging",
                "sinks",
                "update",
                "_Default",
                f"--add-exclusion=name={excl_name},description=Prevent accidental PII or raw prompt ingestion into Cloud Logging,filter={excl_filter}",
            ],
            apply=apply,
            mutating=True,
        )


def ensure_budget_alert(apply: bool) -> None:
    print("\n=== 11. Billing Budget Alert (Operational Alert — NOT a Hard Financial Cap) ===")
    existing = run_gcloud(
        [
            "billing",
            "budgets",
            "list",
            f"--billing-account={BILLING_ACCOUNT_ID}",
            "--format=value(displayName)",
        ],
        apply=True,
        mutating=False,
        check=False,
    )
    budget_name = f"agentes-de-vagas-monthly-{BUDGET_AMOUNT_BRL}brl"
    if budget_name in existing.stdout.splitlines():
        print(f"Exists: Budget {budget_name}")
    else:
        run_gcloud(
            [
                "billing",
                "budgets",
                "create",
                f"--billing-account={BILLING_ACCOUNT_ID}",
                f"--display-name={budget_name}",
                f"--budget-amount={BUDGET_AMOUNT_BRL}BRL",
                f"--filter-projects=projects/{PROJECT_NUMBER}",
                "--threshold-rule=percent=0.5",
                "--threshold-rule=percent=0.8",
                "--threshold-rule=percent=1.0",
            ],
            apply=apply,
            mutating=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent, dry-run-by-default GCP staging bootstrap for Agentes de Vagas."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Explicitly run in dry-run mode (default when --apply is omitted).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes to GCP. Without --apply, runs strictly in dry-run mode.",
    )
    parser.add_argument(
        "--only",
        default="all",
        help=f"Comma-separated subset of steps to run ({','.join(ALL_STEPS)}) or 'all'.",
    )
    parser.add_argument(
        "--enable-firebase",
        action="store_true",
        help="Also enable firebase.googleapis.com if Firebase Auth SDK is selected.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Run read-only preflight verification only.",
    )
    parser.add_argument(
        "--soft-delete-duration",
        default="7d",
        choices=("0s", "7d"),
        help="GCS soft-delete window (7d minimum when enabled; 0s for immediate LGPD purge).",
    )
    args = parser.parse_args()
    if args.dry_run and args.apply:
        parser.error("Cannot combine --dry-run and --apply.")

    if args.only == "all":
        selected = set(ALL_STEPS)
    else:
        selected = {s.strip() for s in args.only.split(",") if s.strip()}
        invalid = selected - set(ALL_STEPS)
        if invalid:
            parser.error(f"Unknown steps in --only: {', '.join(sorted(invalid))}")

    mode = "VERIFY-ONLY" if args.verify_only else ("APPLY" if args.apply else "DRY-RUN")
    print(
        f"Agentes de Vagas GCP Bootstrap | Project: {PROJECT_ID} | Region: {REGION} | Mode: {mode} | Steps: {args.only}"
    )

    verify_preflight()
    if args.verify_only:
        return 0

    if "apis" in selected:
        ensure_apis(args.apply, args.enable_firebase)
    if "sas" in selected:
        ensure_service_accounts(args.apply)
    if "wif" in selected:
        ensure_wif_github(args.apply)
    if "bucket" in selected:
        ensure_gcs_bucket(args.apply, args.soft_delete_duration)
    if "firestore" in selected:
        ensure_firestore(args.apply)
    if "ar" in selected:
        ensure_artifact_registry(args.apply)
    if "tasks" in selected:
        ensure_cloud_tasks(args.apply)
    if "secrets" in selected:
        ensure_secret_shells(args.apply)
    if "logging" in selected:
        ensure_logging_guardrails(args.apply)
    if "budget" in selected:
        ensure_budget_alert(args.apply)

    print("\nBootstrap plan completed cleanly (zero destructive actions).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
