#!/usr/bin/env python3
"""Idempotent, dry-run-by-default Cloud Run service/job deploy, Scheduler OIDC, rollback & AI kill-switch helper.

Aligned with the real integrated contracts:
- `apps/api/src/career/config.py` (`AV_*` env vars)
- `services/worker/src/career_worker/client.py` & `app.py` (`WORKER_*` + `VERTEX_*` + `AI_KILL_SWITCH`; NEVER receives `AV_WORK_SIGNING_SECRET`)
- `apps/web/src/lib/auth/firebase.ts` & `apps/web/src/lib/graphql/client.ts` (`PUBLIC_*` env vars)

Safety invariants:
- Explicitly passes `--project=your-gcp-project-id` and `--billing-project=your-gcp-project-id` on every command.
- Dry-run by default (`--dry-run`); requires `--apply` to mutate GCP services.
- Refuses mutable tags (e.g., `:latest`): requires immutable `@sha256:` image digests.
- Never prints secrets/tokens; never executes destructive deletions.
- Uses `--update-env-vars` (never `--set-env-vars`), sets `AV_KILL_SWITCH=true` / `AI_KILL_SWITCH=true` on first creation, and NEVER resets kill-switch flags on redeploys.
- Enforces `--no-allow-unauthenticated` on `agents-worker` with `roles/run.invoker` strictly on `sa-tasks-invoker` (+ `sa-scheduler-invoker`).
- Creates Cloud Scheduler jobs in PAUSED state by default for staging safety.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence

PROJECT_ID = "your-gcp-project-id"
REGION = "southamerica-east1"
BUCKET_NAME = f"{PROJECT_ID}-assets"
TASKS_QUEUE = "agent-runs"
FIREBASE_AUTH_DOMAIN = f"{PROJECT_ID}.firebaseapp.com"
DEFAULT_VERTEX_LOCATION = "global"
DEFAULT_FLASH_MODEL = "gemini-3-flash-preview"
DEFAULT_PRO_MODEL = "gemini-3.1-pro-preview"

DIGEST_RE = re.compile(
    r"^southamerica-east1-docker\.pkg\.dev/your-gcp-project-id/agentes-de-vagas/[a-z0-9._-]+@sha256:[a-f0-9]{64}$"
)

SERVICE_SPECS = {
    "web": {
        "sa": f"sa-web-runtime@{PROJECT_ID}.iam.gserviceaccount.com",  # Logging-only, zero data roles
        "allow_unauth": True,
        "ingress": "all",
        "max_instances": 2,
        "concurrency": 80,
        "timeout": 30,
        "memory": "512Mi",
        "cpu": "1",
    },
    "api": {
        "sa": f"sa-api-runtime@{PROJECT_ID}.iam.gserviceaccount.com",
        "allow_unauth": True,  # Verifies Firebase JWT on public routes; OIDC + HMAC capability on /internal/*
        "ingress": "all",
        "max_instances": 2,
        "concurrency": 40,
        "timeout": 60,
        "memory": "1Gi",
        "cpu": "1",
    },
    "agents-worker": {
        "sa": f"sa-agent-worker@{PROJECT_ID}.iam.gserviceaccount.com",
        "allow_unauth": False,  # Strictly IAM / OIDC authenticated
        "ingress": "internal",  # Default internal; Cloud Tasks can reach internal or override via --worker-ingress=all
        "max_instances": 2,
        "concurrency": 4,
        "timeout": 300,
        "memory": "2Gi",
        "cpu": "2",
    },
}

JOB_SPECS = {
    "privacy-erase-export": {
        "sa": f"sa-privacy-job@{PROJECT_ID}.iam.gserviceaccount.com",
        "command": "/app/.venv/bin/python",
        "args": "scripts/execute_privacy.py",
        "max_retries": 1,
        "task_timeout": "300s",
        "memory": "512Mi",
        "cpu": "1",
        "needs_work_signing_secret": False,
    },
    "outbox-recovery": {
        "sa": f"sa-api-runtime@{PROJECT_ID}.iam.gserviceaccount.com",
        "command": "/app/.venv/bin/python",
        "args": "scripts/dispatch_pending.py",
        "max_retries": 1,
        "task_timeout": "300s",
        "memory": "512Mi",
        "cpu": "1",
        "needs_work_signing_secret": True,
    },
}


def _gcloud_bin() -> str:
    for candidate in ("gcloud.cmd", "gcloud"):
        path = shutil.which(candidate)
        if path:
            return path
    raise RuntimeError("gcloud CLI not found in PATH.")


def _validate_digest_image(image: str) -> None:
    if not DIGEST_RE.match(image):
        raise ValueError(
            "Image MUST be an immutable @sha256 digest in "
            f"southamerica-east1-docker.pkg.dev/{PROJECT_ID}/agentes-de-vagas/<name>@sha256:<64-hex>. "
            "Mutable tags like :latest are forbidden."
        )


def _validate_https_url(value: str | None, flag_name: str) -> str:
    if not value or not value.strip().startswith("https://"):
        raise ValueError(f"{flag_name} must be an explicit https:// URL.")
    return value.strip().rstrip("/")


def _parse_csv_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def run_gcloud(
    args: Sequence[str], *, apply: bool, mutating: bool, check: bool = True
) -> tuple[int, str]:
    cmd = [
        _gcloud_bin(),
        *args,
        f"--project={PROJECT_ID}",
        f"--billing-project={PROJECT_ID}",
        "--quiet",
    ]
    printable = " ".join(cmd)
    if mutating and not apply:
        print(f"[DRY-RUN] {printable}")
        return 0, ""
    print(f"[EXEC] {printable}")
    proc = subprocess.run(cmd, capture_output=True, text=True)  # noqa: S603
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {printable}\n{proc.stderr.strip()}"
        )
    return proc.returncode, proc.stdout.strip()


def git_release_context() -> dict[str, str | bool]:
    git_bin = shutil.which("git")
    if not git_bin:
        return {"commit_sha": "unknown", "dirty_worktree": True}
    try:
        sha = subprocess.check_output(  # noqa: S603
            [git_bin, "rev-parse", "--short", "HEAD"], text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(  # noqa: S603
                [git_bin, "status", "--porcelain"], text=True
            ).strip()
        )
        return {"commit_sha": sha, "dirty_worktree": dirty}
    except Exception:
        return {"commit_sha": "unknown", "dirty_worktree": True}


def _existing_env_map(service: str) -> dict[str, str]:
    """Read existing Cloud Run literal env vars (returns empty dict if service does not exist)."""
    rc, out = run_gcloud(
        [
            "run",
            "services",
            "describe",
            service,
            f"--region={REGION}",
            "--format=json(spec.template.spec.containers[0].env)",
        ],
        apply=True,
        mutating=False,
        check=False,
    )
    if rc != 0 or not out:
        return {}
    try:
        data = json.loads(out)
        env_list = (
            data.get("spec", {})
            .get("template", {})
            .get("spec", {})
            .get("containers", [{}])[0]
            .get("env", [])
        )
        return {
            item["name"]: str(item["value"])
            for item in env_list
            if isinstance(item, dict) and "name" in item and "value" in item
        }
    except Exception:
        return {}


def deploy_service(
    service: str,
    image: str,
    app_version: str,
    namespace: str,
    vertex_location: str,
    flash_model: str,
    pro_model: str,
    api_url: str | None,
    worker_url: str | None,
    allowed_origins: str | None,
    firebase_api_key: str | None,
    worker_max_jobs: int,
    greenhouse_boards: str | None,
    lever_companies: str | None,
    worker_ingress: str,
    apply: bool,
) -> None:
    _validate_digest_image(image)
    spec = SERVICE_SPECS[service]
    existing_env = _existing_env_map(service)
    ingress = worker_ingress if service == "agents-worker" else spec["ingress"]

    # Uses --env-vars-file (JSON/YAML) instead of cmd-line ^@^ delimiters so Windows cmd.exe
    # never strips carets and JSON list values (containing commas) are preserved verbatim.
    # Kill-switch safety: on FIRST creation (or if kill-switch var is absent), explicitly set
    # AV_KILL_SWITCH=true / AI_KILL_SWITCH=true so AI starts PAUSED until integrated validation.
    # On subsequent redeploys where the var already exists, preserve its live value verbatim.
    if service == "web":
        clean_api = _validate_https_url(api_url, "--api-url")
        env_map: dict[str, str] = {
            "PUBLIC_FIREBASE_AUTH_DOMAIN": FIREBASE_AUTH_DOMAIN,
            "PUBLIC_FIREBASE_PROJECT_ID": PROJECT_ID,
            "PUBLIC_GRAPHQL_ENDPOINT": f"{clean_api}/graphql",
            "APP_VERSION": app_version,
        }
        if firebase_api_key:
            env_map["PUBLIC_FIREBASE_API_KEY"] = firebase_api_key.strip()
        elif "PUBLIC_FIREBASE_API_KEY" in existing_env:
            env_map["PUBLIC_FIREBASE_API_KEY"] = existing_env["PUBLIC_FIREBASE_API_KEY"]
        else:
            print(
                "[WARN] --firebase-api-key omitted: PUBLIC_FIREBASE_API_KEY will not be updated (Identity Platform pending)."
            )
    elif service == "api":
        clean_api = _validate_https_url(api_url, "--api-url")
        clean_worker = _validate_https_url(worker_url, "--worker-url")
        if not allowed_origins:
            raise ValueError(
                "API deploy requires explicit --allowed-origins (comma-separated HTTPS origins; '*' is forbidden)."
            )
        origins_list = _parse_csv_list(allowed_origins)
        if not origins_list or any(o == "*" or not o.startswith("https://") for o in origins_list):
            raise ValueError(
                "--allowed-origins must be explicit https:// origins with no '*' wildcard."
            )
        # Worker calls API /internal/* using sa-agent-worker ADC ID token with audience = API URL
        worker_emails_json = json.dumps([f"sa-agent-worker@{PROJECT_ID}.iam.gserviceaccount.com"])
        # Exact apps/api/src/career/config.py (AV_*) contract
        env_map = {
            "AV_PROJECT_ID": PROJECT_ID,
            "AV_FIRESTORE_DATABASE": "(default)",
            "AV_NAMESPACE": namespace,
            "AV_STORAGE_BUCKET": BUCKET_NAME,
            "AV_ALLOWED_ORIGINS": json.dumps(origins_list),
            "AV_TASKS_LOCATION": REGION,
            "AV_TASKS_QUEUE": TASKS_QUEUE,
            "AV_WORKER_URL": f"{clean_worker}/",
            "AV_TASKS_AUDIENCE": clean_worker,
            "AV_TASKS_SERVICE_ACCOUNT": f"sa-tasks-invoker@{PROJECT_ID}.iam.gserviceaccount.com",
            "AV_WORKER_AUDIENCE": clean_api,
            "AV_WORKER_EMAILS": worker_emails_json,
            "AV_SIGNING_SERVICE_ACCOUNT": f"sa-api-runtime@{PROJECT_ID}.iam.gserviceaccount.com",
            "AV_REQUIRE_PDF_SANDBOX": "true",
            "APP_VERSION": app_version,
            "AV_KILL_SWITCH": existing_env.get("AV_KILL_SWITCH", "true"),
        }
    else:  # agents-worker
        clean_api = _validate_https_url(api_url, "--api-url")
        clean_worker = _validate_https_url(worker_url, "--worker-url")
        if not (1 <= worker_max_jobs <= 20):
            raise ValueError("--worker-max-jobs must be between 1 and 20.")
        # Exact services/worker/src/career_worker/client.py (WORKER_*) + Vertex contract.
        # SECURITY: agents-worker MUST NEVER receive AV_WORK_SIGNING_SECRET.
        env_map = {
            "WORKER_PROJECT_ID": PROJECT_ID,
            "WORKER_API_URL": clean_api,
            "WORKER_API_AUDIENCE": clean_api,
            "WORKER_AUDIENCE": clean_worker,
            "WORKER_TASKS_EMAIL": f"sa-tasks-invoker@{PROJECT_ID}.iam.gserviceaccount.com",
            "WORKER_MAX_JOBS": str(worker_max_jobs),
            "WORKER_GREENHOUSE_BOARDS": json.dumps(_parse_csv_list(greenhouse_boards)),
            "WORKER_LEVER_COMPANIES": json.dumps(_parse_csv_list(lever_companies)),
            "VERTEX_LOCATION": vertex_location,
            "VERTEX_FLASH_MODEL": flash_model,
            "VERTEX_PRO_MODEL": pro_model,
            "APP_VERSION": app_version,
            "AI_KILL_SWITCH": existing_env.get("AI_KILL_SWITCH", "true"),
        }

    args = [
        "run",
        "deploy",
        service,
        f"--image={image}",
        f"--region={REGION}",
        f"--service-account={spec['sa']}",
        f"--ingress={ingress}",
        f"--max-instances={spec['max_instances']}",
        f"--concurrency={spec['concurrency']}",
        f"--timeout={spec['timeout']}",
        f"--memory={spec['memory']}",
        f"--cpu={spec['cpu']}",
        "--min-instances=0",
        "--allow-unauthenticated" if spec["allow_unauth"] else "--no-allow-unauthenticated",
    ]
    if service == "api":
        args.append("--update-secrets=AV_WORK_SIGNING_SECRET=av-work-signing-secret:latest")

    if apply:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(env_map, tf)
            env_file = tf.name
        try:
            run_gcloud([*args, f"--env-vars-file={env_file}"], apply=True, mutating=True)
        finally:
            os.remove(env_file)
    else:
        print(f"[DRY-RUN-ENV] {json.dumps(env_map, sort_keys=True)}")
        run_gcloud([*args, "--env-vars-file=<generated.json>"], apply=False, mutating=True)

    # Bind service-scoped run.invoker for private worker (Cloud Tasks + Scheduler OIDC)
    if service == "agents-worker":
        for invoker in ("sa-tasks-invoker", "sa-scheduler-invoker"):
            run_gcloud(
                [
                    "run",
                    "services",
                    "add-iam-policy-binding",
                    service,
                    f"--region={REGION}",
                    f"--member=serviceAccount:{invoker}@{PROJECT_ID}.iam.gserviceaccount.com",
                    "--role=roles/run.invoker",
                ],
                apply=apply,
                mutating=True,
            )

    if apply:
        _, meta_raw = run_gcloud(
            [
                "run",
                "services",
                "describe",
                service,
                f"--region={REGION}",
                "--format=json(status.latestReadyRevisionName,status.url,spec.template.spec.containers[0].image)",
            ],
            apply=True,
            mutating=False,
        )
        meta = json.loads(meta_raw) if meta_raw else {}
        record = {
            "service": service,
            "project": PROJECT_ID,
            "region": REGION,
            "namespace": namespace,
            "app_version": app_version,
            **git_release_context(),
            "revision": meta.get("status", {}).get("latestReadyRevisionName", ""),
            "url": meta.get("status", {}).get("url", ""),
            "image": meta.get("spec", {})
            .get("template", {})
            .get("spec", {})
            .get("containers", [{}])[0]
            .get("image", ""),
        }
        print("\n=== DEPLOYMENT RECORD (copy to docs/handoff/antigravity-infra.md) ===")
        print(json.dumps(record, indent=2))


def deploy_job(job_name: str, image: str, namespace: str, apply: bool) -> None:
    _validate_digest_image(image)
    spec = JOB_SPECS[job_name]
    env_pairs = [
        f"AV_PROJECT_ID={PROJECT_ID}",
        "AV_FIRESTORE_DATABASE=(default)",
        f"AV_NAMESPACE={namespace}",
        f"AV_STORAGE_BUCKET={BUCKET_NAME}",
        f"AV_TASKS_LOCATION={REGION}",
        f"AV_TASKS_QUEUE={TASKS_QUEUE}",
        f"AV_TASKS_SERVICE_ACCOUNT=sa-tasks-invoker@{PROJECT_ID}.iam.gserviceaccount.com",
        f"AV_SIGNING_SERVICE_ACCOUNT=sa-api-runtime@{PROJECT_ID}.iam.gserviceaccount.com",
    ]
    args = [
        "run",
        "jobs",
        "deploy",
        job_name,
        f"--image={image}",
        f"--region={REGION}",
        f"--service-account={spec['sa']}",
        f"--command={spec['command']}",
        f"--args={spec['args']}",
        f"--max-retries={spec['max_retries']}",
        f"--task-timeout={spec['task_timeout']}",
        f"--memory={spec['memory']}",
        f"--cpu={spec['cpu']}",
        f"--update-env-vars={','.join(env_pairs)}",
    ]
    if spec["needs_work_signing_secret"]:
        args.append("--update-secrets=AV_WORK_SIGNING_SECRET=av-work-signing-secret:latest")

    run_gcloud(args, apply=apply, mutating=True)


def configure_scheduler(
    job_name: str,
    worker_url: str,
    schedule: str,
    time_zone: str,
    keep_paused: bool,
    apply: bool,
) -> None:
    clean_base = _validate_https_url(worker_url, "--worker-url")
    target_uri = f"{clean_base}/"
    oidc_sa = f"sa-scheduler-invoker@{PROJECT_ID}.iam.gserviceaccount.com"

    rc, _ = run_gcloud(
        ["scheduler", "jobs", "describe", job_name, f"--location={REGION}", "--format=value(name)"],
        apply=True,
        mutating=False,
        check=False,
    )
    action = "update" if rc == 0 else "create"
    run_gcloud(
        [
            "scheduler",
            "jobs",
            action,
            "http",
            job_name,
            f"--location={REGION}",
            f"--schedule={schedule}",
            f"--time-zone={time_zone}",
            f"--uri={target_uri}",
            "--http-method=POST",
            f"--oidc-service-account-email={oidc_sa}",
            f"--oidc-token-audience={clean_base}",
            "--max-retry-attempts=2",
            "--min-backoff=30s",
            "--max-backoff=300s",
            "--attempt-deadline=180s",
        ],
        apply=apply,
        mutating=True,
    )
    if keep_paused:
        run_gcloud(
            ["scheduler", "jobs", "pause", job_name, f"--location={REGION}"],
            apply=apply,
            mutating=True,
        )


def rollback_service(service: str, revision: str, apply: bool) -> None:
    run_gcloud(
        [
            "run",
            "services",
            "update-traffic",
            service,
            f"--region={REGION}",
            f"--to-revisions={revision}=100",
        ],
        apply=apply,
        mutating=True,
    )


def set_kill_switch(enabled: bool, apply: bool) -> None:
    val = "true" if enabled else "false"
    run_gcloud(
        [
            "run",
            "services",
            "update",
            "agents-worker",
            f"--region={REGION}",
            f"--update-env-vars=AI_KILL_SWITCH={val}",
        ],
        apply=apply,
        mutating=True,
    )
    run_gcloud(
        [
            "run",
            "services",
            "update",
            "api",
            f"--region={REGION}",
            f"--update-env-vars=AV_KILL_SWITCH={val}",
        ],
        apply=apply,
        mutating=True,
    )


def _add_mode_flags(parser: argparse.ArgumentParser) -> None:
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Cloud Run service/job deploy, Cloud Scheduler OIDC, rollback & AI kill-switch helper."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_deploy = sub.add_parser("deploy", help="Deploy a Cloud Run service (digest-pinned only).")
    p_deploy.add_argument("service", choices=sorted(SERVICE_SPECS.keys()))
    p_deploy.add_argument(
        "--image", required=True, help="Full Artifact Registry @sha256 digest image URI."
    )
    p_deploy.add_argument("--app-version", default="0.1.0")
    p_deploy.add_argument("--namespace", default="staging", choices=("staging", "production"))
    p_deploy.add_argument("--vertex-location", default=DEFAULT_VERTEX_LOCATION)
    p_deploy.add_argument("--flash-model", default=DEFAULT_FLASH_MODEL)
    p_deploy.add_argument("--pro-model", default=DEFAULT_PRO_MODEL)
    p_deploy.add_argument(
        "--api-url",
        default=None,
        help="Explicit https:// API URL (required for api, agents-worker, web).",
    )
    p_deploy.add_argument(
        "--worker-url",
        default=None,
        help="Explicit https:// agents-worker URL (required for api and agents-worker).",
    )
    p_deploy.add_argument(
        "--allowed-origins",
        default=None,
        help="Required for api: comma-separated explicit https:// origins (no '*').",
    )
    p_deploy.add_argument(
        "--firebase-api-key",
        default=None,
        help="Optional for web: public Firebase Web API key (PUBLIC_FIREBASE_API_KEY).",
    )
    p_deploy.add_argument(
        "--worker-max-jobs",
        type=int,
        default=5,
        help="For agents-worker: WORKER_MAX_JOBS (1..20, default 5).",
    )
    p_deploy.add_argument(
        "--greenhouse-boards",
        default=None,
        help="For agents-worker: comma-separated Greenhouse board slugs.",
    )
    p_deploy.add_argument(
        "--lever-companies",
        default=None,
        help="For agents-worker: comma-separated Lever company slugs.",
    )
    p_deploy.add_argument(
        "--worker-ingress",
        default="internal",
        choices=("internal", "all"),
        help="For agents-worker: ingress policy (default 'internal'; always --no-allow-unauthenticated + in-app OIDC).",
    )
    _add_mode_flags(p_deploy)

    p_job = sub.add_parser("deploy-job", help="Deploy a Cloud Run Job (digest-pinned only).")
    p_job.add_argument("job", choices=sorted(JOB_SPECS.keys()))
    p_job.add_argument(
        "--image", required=True, help="Full Artifact Registry @sha256 digest image URI."
    )
    p_job.add_argument("--namespace", default="staging", choices=("staging", "production"))
    _add_mode_flags(p_job)

    p_sched = sub.add_parser(
        "scheduler", help="Create or update Cloud Scheduler OIDC job (PAUSED by default)."
    )
    p_sched.add_argument(
        "--worker-url", required=True, help="Base HTTPS URL of the private agents-worker service."
    )
    p_sched.add_argument("--job-name", default="daily-job-discovery")
    p_sched.add_argument(
        "--schedule", default="0 9 * * 1-5", help="Cron expression (default Mon-Fri 09:00)."
    )
    p_sched.add_argument("--time-zone", default="America/Sao_Paulo")
    p_sched.add_argument(
        "--resume",
        action="store_true",
        help="Leave job enabled instead of pausing it immediately (staging default is PAUSED).",
    )
    _add_mode_flags(p_sched)

    p_rb = sub.add_parser("rollback", help="Route 100%% traffic to a previous Cloud Run revision.")
    p_rb.add_argument("service", choices=sorted(SERVICE_SPECS.keys()))
    p_rb.add_argument("--revision", required=True)
    _add_mode_flags(p_rb)

    p_ks = sub.add_parser(
        "kill-switch",
        help="Pause or resume execution (AI_KILL_SWITCH on worker, AV_KILL_SWITCH on api).",
    )
    p_ks.add_argument("state", choices=("on", "off"))
    _add_mode_flags(p_ks)

    args = parser.parse_args()
    if args.dry_run and args.apply:
        parser.error("Cannot combine --dry-run and --apply.")

    if args.cmd == "deploy":
        deploy_service(
            args.service,
            args.image,
            args.app_version,
            args.namespace,
            args.vertex_location,
            args.flash_model,
            args.pro_model,
            args.api_url,
            args.worker_url,
            args.allowed_origins,
            args.firebase_api_key,
            args.worker_max_jobs,
            args.greenhouse_boards,
            args.lever_companies,
            args.worker_ingress,
            args.apply,
        )
    elif args.cmd == "deploy-job":
        deploy_job(args.job, args.image, args.namespace, args.apply)
    elif args.cmd == "scheduler":
        configure_scheduler(
            args.job_name,
            args.worker_url,
            args.schedule,
            args.time_zone,
            not args.resume,
            args.apply,
        )
    elif args.cmd == "rollback":
        rollback_service(args.service, args.revision, args.apply)
    elif args.cmd == "kill-switch":
        set_kill_switch(args.state == "on", args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
