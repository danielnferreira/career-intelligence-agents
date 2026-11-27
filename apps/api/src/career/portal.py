"""Typed UI projection over the same tenant repository used by the core API."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, cast

import strawberry
from graphql import GraphQLError
from starlette.concurrency import run_in_threadpool
from strawberry.types import Info

from career.applications import STAGES, change_stage, confirm_manual, stage_of
from career.models import Entity, JobInput, Preferences, now
from career.portal_types import (
    AgentDagNode,
    AgentLogEntry,
    AgentRunRecord,
    AgentUsage,
    AiUsageSummary,
    ApplicationResult,
    ApplicationStage,
    BaseCvDocument,
    DashboardSummary,
    DiffSegment,
    DocumentLanguage,
    EvidenceCitation,
    JobRequirement,
    ManualApplicationInput,
    MarketIntelligence,
    ModelUsage,
    Opportunity,
    OpportunityFilterInput,
    PrivacyResult,
    QaCheckItem,
    RunResult,
    SalaryRange,
    SkillCoverage,
    SourceHealth,
    TailoredResume,
    WorkModeCount,
)
from career.privacy import Privacy
from career.repository import AccountLocked, Conflict, QuerySpec
from career.resumes import approve_resume
from career.service import DomainError, Service, search_tokens, validate_url


def resolver(fn):
    from functools import wraps

    @wraps(fn)
    async def invoke(*args, **kwargs):
        try:
            return await run_in_threadpool(fn, *args, **kwargs)
        except DomainError as error:
            raise GraphQLError(error.message, extensions={"code": error.code}) from None
        except Conflict:
            raise GraphQLError(
                "Resource changed; reload and retry", extensions={"code": "CONFLICT"}
            ) from None
        except AccountLocked:
            raise GraphQLError(
                "Account erasure is in progress", extensions={"code": "ACCOUNT_LOCKED"}
            ) from None
        except (ValueError, TypeError):
            raise GraphQLError("Invalid input", extensions={"code": "INVALID_INPUT"}) from None

    return invoke


def instant(value) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def estimated(rows: list[Entity]) -> float | None:
    if any(
        not row.data.get("usage_known", True) or row.data.get("estimated_cost_usd") is None
        for row in rows
    ):
        return None
    return sum(row.data["estimated_cost_usd"] for row in rows)


def salary_disclosed(data: dict) -> bool:
    salary = data.get("salary") or {}
    return salary.get("minimum") is not None or salary.get("maximum") is not None


class Portal:
    def __init__(self, service: Service):
        self.s = service

    def rows(self, kind: str, limit: int = 1000, filters=None, projection=None) -> list[Entity]:
        self.s.ensure_active()
        order = next((path for path, op, _ in filters or [] if op in (">=", "<=")), "id")
        return self.s.repo.query(
            self.s.p,
            kind,
            QuerySpec(
                limit, filters or [], order=order, descending=order != "id", projection=projection
            ),
        )

    def count(self, kind: str, filters=None) -> int:
        self.s.ensure_active()
        return int(self.s.repo.aggregate(self.s.p, kind, filters or [], {})["count"])

    def evidence(self, row: Entity) -> EvidenceCitation:
        data = row.data
        return EvidenceCitation(
            id=strawberry.ID(row.id),
            source_document_id=strawberry.ID(data["document_id"]),
            source_language=DocumentLanguage(data["language"]),
            source_page=data["page"],
            section=data["section"],
            excerpt=data["excerpt"],
            origin="BASE_CV",
            verified_by_user=data.get("user_verified", False),
        )

    def opportunity(self, row: Entity, *, detail: bool = False) -> Opportunity:
        data = row.data
        application = self.s.get("applications", row.id)
        assessment = (
            self.s.get("match_assessments", data["assessment_id"])
            if data.get("assessment_id")
            else None
        )
        profile = self.s.get("profiles", "current")
        if assessment and (not profile or assessment.data["profile_version"] != profile.version):
            assessment = None
        match = assessment.data if assessment else {}
        gaps = [
            item["rationale"]
            for item in match.get("assessments", [])
            if item["status"] in ("gap", "unknown", "partial")
        ]
        evidence: list[EvidenceCitation] = []
        requirements = []
        if detail:
            for item in match.get("assessments", []):
                requirement = self.s.get("requirements", item["requirement_id"])
                if requirement:
                    requirements.append(
                        JobRequirement(
                            id=strawberry.ID(requirement.id),
                            text=requirement.data["text"],
                            mandatory=requirement.data["mandatory"],
                            matched_evidence_ids=item["evidence_ids"],
                            is_gap=item["status"] in ("gap", "unknown", "partial"),
                        )
                    )
                for key in item["evidence_ids"]:
                    ev = self.s.get("evidence", key)
                    if ev and key not in {str(value.id) for value in evidence}:
                        evidence.append(self.evidence(ev))
        salary = data.get("salary")
        compensation = (
            SalaryRange(
                min=salary.get("minimum"),
                max=salary.get("maximum"),
                currency=salary.get("currency"),
                period={"month": "MONTHLY", "year": "YEARLY", "hour": "HOURLY"}.get(
                    salary.get("period")
                ),
                disclosed=salary.get("minimum") is not None or salary.get("maximum") is not None,
            )
            if salary
            else None
        )
        return Opportunity(
            id=strawberry.ID(row.id),
            title=data["title"],
            company=data.get("company"),
            ats_source=data["source"],
            canonical_url=data.get("canonical_url"),
            verification_status=data["status"].upper(),
            verified_at=instant(data.get("verified_at")),
            verification_reason=data.get("verification_reason"),
            work_mode=data.get("work_mode", "unknown").upper(),
            location=data.get("location"),
            language=DocumentLanguage(data["language"]) if data.get("language") else None,
            fit_score=match.get("fit_score"),
            confidence_score=match.get("confidence"),
            gaps_count=len(gaps),
            merged_sources_count=data.get("merged_sources_count", 1),
            posted_at=instant(data.get("posted_at")),
            discovered_at=row.created_at,
            prompt_injection_flagged=data.get("prompt_injection_flagged", False),
            salary=compensation,
            stage=ApplicationStage(stage_of(application.data if application else {})),
            sanitized_description=data["description"] if detail else "",
            ai_summary=match.get("summary") or data.get("ai_summary"),
            requirements=requirements,
            matched_evidence=evidence,
            gaps=gaps,
        )

    def opportunities(self, filter: OpportunityFilterInput | None = None) -> list[Opportunity]:
        filter = filter or OpportunityFilterInput()
        if not 1 <= filter.limit <= 100:
            raise DomainError("INVALID_PAGE", "Limit must be between 1 and 100")
        conditions: list[tuple[str, str, Any]] = []
        for key, value in (
            ("status", filter.verification_status),
            ("work_mode", filter.work_mode),
            ("source", filter.source),
        ):
            if value:
                conditions.append((f"data.{key}", "==", value.lower()))
        if filter.search:
            terms = search_tokens(filter.search)
            if not 1 <= len(terms) <= 10:
                raise DomainError("INVALID_SEARCH", "Search requires 1-10 words")
            conditions.append(("data.search_tokens", "array_contains_any", terms))
        if filter.min_fit_score is not None:
            conditions.append(("data.fit_score", ">=", filter.min_fit_score))
            profile = self.s.get("profiles", "current")
            if not profile:
                return []
            conditions.append(("data.assessment_profile_version", "==", profile.version))
        rows = self.rows("jobs", filter.limit, conditions)
        return [
            self.opportunity(row)
            for row in rows
            if not row.data.get("archived")
            and (not filter.has_salary_only or salary_disclosed(row.data))
        ]

    def resume(self, row: Entity) -> TailoredResume:
        data = row.data
        job = self.s.get("jobs", data["job_id"])
        evidence = [self.s.get("evidence", key) for key in data["evidence_ids"]]
        return TailoredResume(
            id=strawberry.ID(row.id),
            job_id=strawberry.ID(data["job_id"]),
            job_title=job.data["title"] if job else "",
            company=job.data.get("company") if job else None,
            language=DocumentLanguage(data["language"]),
            version_number=data.get("version_number", row.version),
            official_filename=data["filename"],
            storage_object_key=data["object_key"],
            sha256=data["sha256"],
            created_at=row.created_at,
            fact_qa_status=data["factual_qa"].upper(),
            visual_qa_status=data["visual_qa"].upper(),
            selectable_text_verified=data["text_qa"] == "passed",
            page_count=data["page_count"],
            overflow_detected=False,
            approval_status="APPROVED" if data["approval"] == "approved" else "PENDING_REVIEW",
            approved_at=instant(data.get("approved_at")),
            diff_segments=[DiffSegment(**item) for item in data.get("diff_segments", [])],
            fact_qa_checks=[
                QaCheckItem(id=key, label=key, status=data[key].upper())
                for key in ("factual_qa", "text_qa", "visual_qa")
            ],
            evidence_map=[self.evidence(item) for item in evidence if item],
        )

    def run(self, row: Entity) -> AgentRunRecord:
        data, event = row.data, row.data["event"]
        usage = self.rows("usage_events", filters=[("data.run_id", "==", row.id)])
        nodes = self.rows("agent_runs", filters=[("data.run_id", "==", row.id)])
        nodes_by_agent = {
            item.data["agent"]: item for item in sorted(nodes, key=lambda row: row.updated_at)
        }
        usage_by_agent: dict[str, list[Entity]] = defaultdict(list)
        for item in usage:
            usage_by_agent[item.data["agent"]].append(item)

        def node(item):
            samples = usage_by_agent[item.data["agent"]]
            return AgentDagNode(
                id=item.id,
                label=item.data["agent"],
                status={
                    "running": "RUNNING",
                    "succeeded": "COMPLETED",
                    "failed": "FAILED",
                    "cancelled": "CANCELLED",
                }[item.data["state"]],
                model_used=", ".join(sorted({sample.data["model"] for sample in samples})) or None,
                latency_ms=sum(sample.data["latency_ms"] for sample in samples)
                if samples
                else None,
                input_tokens=sum(sample.data["input_tokens"] for sample in samples),
                output_tokens=sum(sample.data["output_tokens"] for sample in samples),
                estimated_cost_usd=estimated(samples),
            )

        state = {
            "queued": "PENDING",
            "running": "RUNNING",
            "succeeded": "COMPLETED",
            "cancel_requested": "RUNNING",
            "cancelled": "CANCELLED",
            "failed": "FAILED",
            "dead_letter": "FAILED",
        }[data["state"]]
        return AgentRunRecord(
            run_id=strawberry.ID(row.id),
            version=row.version,
            correlation_id=event["correlation_id"],
            workflow_name=event["operation"],
            trigger=event.get("payload", {}).get("trigger", "USER_ACTION"),
            status=state,
            started_at=row.created_at,
            updated_at=row.updated_at,
            checkpoint_id=data.get("latest_checkpoint_id"),
            model_tier=None,
            total_tokens=sum(
                item.data["input_tokens"] + item.data["output_tokens"] for item in usage
            ),
            estimated_cost_usd=estimated(usage),
            error_code=data.get("last_error_code"),
            error_message=None,
            nodes=[node(item) for item in nodes_by_agent.values()],
            sanitized_logs=[
                AgentLogEntry(
                    timestamp=instant(item.data.get("completed_at")) or item.updated_at,
                    level="ERROR" if item.data["state"] == "failed" else "INFO",
                    node_id=item.data["agent"],
                    message=(
                        f"{item.data['state'].upper()}"
                        + (f" ({item.data['error_code']})" if item.data.get("error_code") else "")
                    ),
                )
                for item in sorted(nodes_by_agent.values(), key=lambda r: r.updated_at)
            ],
        )

    def dashboard(self) -> DashboardSummary:
        prefs = self.s.get("search_preferences", "current")
        threshold = Preferences.model_validate(prefs.data).minimum_match if prefs else 80
        profile = self.s.get("profiles", "current")
        high_fit_count = (
            self.count(
                "jobs",
                [
                    ("data.fit_score", ">=", threshold),
                    ("data.assessment_profile_version", "==", profile.version),
                ],
            )
            if profile
            else 0
        )
        counts = {
            stage: self.count("applications", [("data.status", "==", status.value)])
            for stage, status in STAGES.items()
        }
        counts["DISCOVERED"] += max(0, self.count("jobs") - self.count("applications"))
        counts["CV_APPROVED"] = self.count("applications", [("data.stage", "==", "CV_APPROVED")])
        counts["READY_TO_APPLY"] -= counts["CV_APPROVED"]
        runs = self.rows("workflow_runs", 10)
        return DashboardSummary(
            active_verified_jobs=self.count("jobs", [("data.status", "==", "active")]),
            high_fit_jobs_count=high_fit_count,
            cvs_awaiting_review=self.count(
                "resume_versions", [("data.approval", "==", "needs_human_review")]
            ),
            manual_applications_active=self.count(
                "applications", [("data.status", "==", "sent_manually")]
            ),
            last_discovery_run_at=max(
                (row.created_at for row in runs if row.data["event"]["operation"] == "search"),
                default=None,
            ),
            pipeline_counts=cast(Any, counts),
            priority_opportunities=self.opportunities(
                OpportunityFilterInput(min_fit_score=threshold, limit=10)
            ),
            active_runs=[
                self.run(row)
                for row in runs
                if row.data["state"] in ("queued", "running", "cancel_requested")
            ],
        )

    def market(self) -> MarketIntelligence:
        rows = self.rows(
            "jobs", 1000, projection=["data.status", "data.work_mode", "data.salary", "data.source"]
        )
        modes = Counter(row.data.get("work_mode", "unknown").upper() for row in rows)
        sources = sorted({row.data["source"] for row in rows})
        # Derive real skill/requirement demand & candidate evidence coverage from stored assessments.
        req_rows = self.rows("requirements", 500)
        req_by_id = {row.id: row.data for row in req_rows}
        match_rows = self.rows("match_assessments", 500)
        demand_counts: Counter[str] = Counter()
        covered_skills: set[str] = set()
        for m in match_rows:
            for item in m.data.get("assessments", []):
                req = req_by_id.get(item.get("requirement_id", ""))
                if not req:
                    continue
                label = str(req.get("text") or "").strip()
                if not label:
                    continue
                if len(label) > 80:
                    label = label[:77] + "..."
                demand_counts[label] += 1
                if item.get("status") in ("met", "partial") and item.get("evidence_ids"):
                    covered_skills.add(label)
        skill_coverage = [
            SkillCoverage(
                skill=skill,
                demand_count=count,
                candidate_has_evidence=skill in covered_skills,
            )
            for skill, count in demand_counts.most_common(25)
        ]
        return MarketIntelligence(
            sample_size=len(rows),
            period_start=min((row.created_at for row in rows), default=None),
            period_end=max((row.created_at for row in rows), default=None),
            sources=sources,
            limitations=[
                "Sample reflects up to 1000 stored opportunities; undisclosed salaries remain null."
            ],
            salary_disclosure_rate_pct=100
            * sum(salary_disclosed(row.data) for row in rows)
            / len(rows)
            if rows
            else None,
            skill_coverage=skill_coverage,
            work_mode_breakdown=[
                WorkModeCount(mode=mode, count=count) for mode, count in modes.items()
            ],
            source_health=[
                SourceHealth(
                    source=source,
                    active_jobs=sum(
                        row.data["source"] == source and row.data["status"] == "active"
                        for row in rows
                    ),
                    last_fetched_at=max(
                        (row.updated_at for row in rows if row.data["source"] == source),
                        default=None,
                    ),
                    healthy=any(
                        row.data["source"] == source and row.data["status"] == "active"
                        for row in rows
                    )
                    or None,
                )
                for source in sources
            ],
        )

    def usage(self) -> AiUsageSummary:
        month = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        rows = self.rows(
            "usage_events", 1001, [("created_at", ">=", month.isoformat().replace("+00:00", "Z"))]
        )
        if len(rows) > 1000:
            raise DomainError("USAGE_ROLLUP_REQUIRED", "Usage rollup is required for this volume")
        models, agents = defaultdict(list), defaultdict(list)
        for row in rows:
            models[row.data["model"]].append(row)
            agents[row.data["agent"]].append(row)
        day_quota = self.s.get("ai_quotas", now().date().isoformat())
        cost_limit = self.s.settings.daily_estimated_cost_limit_usd
        day_cost = float((day_quota.data if day_quota else {}).get("cost_reserved_usd", 0.0))
        if day_cost >= cost_limit:
            quota_status = "EXCEEDED"
        elif day_cost >= cost_limit * 0.8:
            quota_status = "WARNING"
        else:
            quota_status = "OK"
        return AiUsageSummary(
            period_label=month.strftime("%Y-%m"),
            monthly_budget_usd=None,
            estimated_spend_usd=estimated(rows),
            billed_spend_usd=None,
            last_billing_sync_at=None,
            kill_switch_active=self.s.execution_disabled(),
            quota_status=quota_status,
            by_model=[
                ModelUsage(
                    model=model,
                    calls=len(values),
                    input_tokens=sum(row.data["input_tokens"] for row in values),
                    output_tokens=sum(row.data["output_tokens"] for row in values),
                    estimated_cost_usd=estimated(values),
                )
                for model, values in models.items()
            ],
            by_agent=[
                AgentUsage(
                    agent_name=agent,
                    runs=len({row.data["run_id"] for row in values}),
                    total_tokens=sum(
                        row.data["input_tokens"] + row.data["output_tokens"] for row in values
                    ),
                    estimated_cost_usd=estimated(values),
                )
                for agent, values in agents.items()
            ],
        )


def portal(info: Info) -> Portal:
    return Portal(info.context["service"])


@strawberry.type
class PortalQuery:
    @strawberry.field
    @resolver
    def dashboard_summary(self, info: Info) -> DashboardSummary:
        return portal(info).dashboard()

    @strawberry.field
    @resolver
    def opportunities(
        self, info: Info, filter: OpportunityFilterInput | None = None
    ) -> list[Opportunity]:
        return portal(info).opportunities(filter)

    @strawberry.field
    @resolver
    def opportunity(self, info: Info, id: strawberry.ID) -> Opportunity | None:
        row = portal(info).s.get("jobs", str(id))
        return portal(info).opportunity(row, detail=True) if row else None

    @strawberry.field
    @resolver
    def tailored_resumes(self, info: Info) -> list[TailoredResume]:
        return [portal(info).resume(row) for row in portal(info).rows("resume_versions", 20)]

    @strawberry.field
    @resolver
    def workflow_records(self, info: Info) -> list[AgentRunRecord]:
        return [portal(info).run(row) for row in portal(info).rows("workflow_runs", 20)]

    @strawberry.field
    @resolver
    def market_intelligence(self, info: Info) -> MarketIntelligence:
        return portal(info).market()

    @strawberry.field
    @resolver
    def ai_usage(self, info: Info) -> AiUsageSummary:
        return portal(info).usage()

    @strawberry.field
    @resolver
    def base_cvs(self, info: Info) -> list[BaseCvDocument]:
        return [
            BaseCvDocument(
                id=strawberry.ID(row.id),
                language=DocumentLanguage(row.data["language"]),
                filename=row.data["filename"],
                sha256=row.data["sha256"],
                uploaded_at=row.created_at,
                page_count=row.data["page_count"],
                immutable=True,
            )
            for row in portal(info).rows("resume_templates", 100)
        ]

    @strawberry.field
    @resolver
    def evidence_citations(self, info: Info) -> list[EvidenceCitation]:
        return [portal(info).evidence(row) for row in portal(info).rows("evidence", 20)]


@strawberry.type
class PortalMutation:
    @strawberry.mutation
    @resolver
    def update_application_stage(
        self, info: Info, job_id: strawberry.ID, stage: ApplicationStage
    ) -> ApplicationResult:
        row = change_stage(portal(info).s, str(job_id), stage.value)
        return ApplicationResult(
            id=strawberry.ID(row.id), stage=ApplicationStage(stage_of(row.data))
        )

    @strawberry.mutation
    @resolver
    def confirm_manual_application(
        self, info: Info, input: ManualApplicationInput
    ) -> ApplicationResult:
        row = confirm_manual(
            portal(info).s,
            str(input.job_id),
            input.external_submission_url,
            input.submitted_at_iso,
            input.confirmed,
            str(input.attached_resume_version_id) if input.attached_resume_version_id else None,
            input.notes,
        )
        return ApplicationResult(id=strawberry.ID(row.id), stage=ApplicationStage.APPLIED_MANUALLY)

    @strawberry.mutation
    @resolver
    def trigger_cv_adaptation(
        self, info: Info, job_id: strawberry.ID, language: DocumentLanguage
    ) -> RunResult:
        s = portal(info).s
        templates = s.repo.list(s.p, "resume_templates", "", 100)
        template = next((row for row in templates if row.data["language"] == language.value), None)
        if template is None:
            raise DomainError("TEMPLATE_REQUIRED", "Upload a base resume for this language")
        row = s.request_resume(str(job_id), "resume-" + s.correlation, template.id)
        return RunResult(run_id=strawberry.ID(row.id), status=row.data["state"].upper())

    @strawberry.mutation
    @resolver
    def approve_tailored_resume(
        self, info: Info, resume_version_id: strawberry.ID
    ) -> TailoredResume:
        s = portal(info).s
        row = s.get("resume_versions", str(resume_version_id))
        if not row:
            raise DomainError("NOT_FOUND", "Resume not found")
        return portal(info).resume(approve_resume(s, row.id, row.version))

    @strawberry.mutation
    @resolver
    def import_manual_opportunity(
        self,
        info: Info,
        url: str,
        raw_description: str,
        title: str | None = None,
        company: str | None = None,
    ) -> Opportunity:
        if url:
            validate_url(url)
        data = JobInput(
            title=title or "", company=company or None, description=raw_description
        ).model_dump()
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        s = portal(info).s
        old = s.get("jobs", digest)
        row = old or s.create_immutable(
            "jobs",
            digest,
            {
                **data,
                "status": "unknown",
                "salary": None,
                "source": "manual",
                "content_hash": hashlib.sha256(raw_description.encode()).hexdigest(),
                "canonical_url": url or None,
                "verified_at": None,
                "trust": "untrusted_source_data",
                "work_mode": "unknown",
                "archived": False,
                "search_tokens": search_tokens(f"{title} {company or ''}"),
            },
        )
        return portal(info).opportunity(row)

    @strawberry.mutation
    @resolver
    def delete_account_cascade(self, info: Info, confirmation_token: str) -> PrivacyResult:
        if confirmation_token not in ("DELETE", "EXCLUIR"):
            raise DomainError(
                "CONFIRMATION_REQUIRED", "Type DELETE or EXCLUIR to confirm account erasure"
            )
        s = portal(info).s
        row = Privacy(s).request(
            "erase", "delete-account-" + hashlib.sha256(s.p.user_id.encode()).hexdigest()
        )
        return PrivacyResult(
            operation_id=strawberry.ID(row.id),
            accepted=True,
            deleted=False,
            status=row.data["state"],
            correlation_id=s.correlation,
        )
