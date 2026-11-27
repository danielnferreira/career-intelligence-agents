import hashlib
import json
from functools import wraps
from typing import Any, cast

import strawberry
from graphql import GraphQLError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from strawberry.extensions import MaxAliasesLimiter, MaxTokensLimiter, QueryDepthLimiter
from strawberry.scalars import JSON
from strawberry.types import Info

from career.domain import (
    AgentRunData,
    ApplicationData,
    EvidenceData,
    JobData,
    JobFilters,
    JobSort,
    MarketInsightData,
    MatchAssessmentData,
    ProfileData,
    ResumeTemplateData,
    ResumeVersionData,
    UsageEventData,
    WorkflowRunData,
)
from career.gql_types import (
    AgentView,
    ApplicationView,
    EvidenceView,
    JobFilterInput,
    JobView,
    MarketView,
    MatchAssessmentView,
    PreferencesView,
    ProfileUpdateInput,
    ProfileView,
    ResumeVersionView,
    SearchPreferencesInput,
    TemplateView,
    UsageView,
    WorkflowView,
)
from career.models import ApplicationStatus, Entity, JobInput, Preferences, ProfileInput
from career.portal import PortalMutation, PortalQuery
from career.query_budget import QueryBudget
from career.repository import AccountLocked, Conflict
from career.service import DomainError, Service, search_tokens, validate_url


def threaded(fn):
    """Keep blocking Google SDK calls outside the ASGI event loop."""

    @wraps(fn)
    async def resolve(*args, **kwargs):
        try:
            return await run_in_threadpool(fn, *args, **kwargs)
        except DomainError as error:
            raise GraphQLError(error.message, extensions={"code": error.code}) from None
        except AccountLocked:
            raise GraphQLError(
                "Account erasure is in progress", extensions={"code": "ACCOUNT_LOCKED"}
            ) from None
        except Conflict:
            raise GraphQLError(
                "Resource version changed", extensions={"code": "CONFLICT"}
            ) from None

    return resolve


@strawberry.type
class Record:
    id: strawberry.ID
    version: int
    created_at: str
    updated_at: str
    data: JSON

    @strawberry.field
    def job_data(self) -> JobView | None:
        data = cast(dict, self.data)
        if "description" not in data:
            return None
        return cast(Any, JobView).from_pydantic(
            JobData.model_validate({k: v for k, v in data.items() if k != "search_tokens"})
        )

    @strawberry.field
    def profile_data(self) -> ProfileView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, ProfileView).from_pydantic(ProfileData.model_validate(data))
            if "consent_version" in data
            else None
        )

    @strawberry.field
    def resume_data(self) -> ResumeVersionView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, ResumeVersionView).from_pydantic(ResumeVersionData.model_validate(data))
            if "job_snapshot_id" in data and "template_id" in data
            else None
        )

    @strawberry.field
    def match_data(self) -> MatchAssessmentView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, MatchAssessmentView).from_pydantic(MatchAssessmentData.model_validate(data))
            if "assessments" in data
            else None
        )

    @strawberry.field
    def usage_data(self) -> UsageView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, UsageView).from_pydantic(UsageEventData.model_validate(data))
            if "input_tokens" in data
            else None
        )

    @strawberry.field
    def workflow_data(self) -> WorkflowView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, WorkflowView).from_pydantic(WorkflowRunData.model_validate(data))
            if "event" in data
            else None
        )

    @strawberry.field
    def evidence_data(self) -> EvidenceView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, EvidenceView).from_pydantic(EvidenceData.model_validate(data))
            if "excerpt" in data and "document_id" in data
            else None
        )

    @strawberry.field
    def template_data(self) -> TemplateView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, TemplateView).from_pydantic(ResumeTemplateData.model_validate(data))
            if "pages" in data and "sha256" in data
            else None
        )

    @strawberry.field
    def application_data(self) -> ApplicationView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, ApplicationView).from_pydantic(ApplicationData.model_validate(data))
            if "manually_confirmed" in data
            else None
        )

    @strawberry.field
    def agent_data(self) -> AgentView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, AgentView).from_pydantic(AgentRunData.model_validate(data))
            if "agent" in data and "started_at" in data
            else None
        )

    @strawberry.field
    def market_data(self) -> MarketView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, MarketView).from_pydantic(MarketInsightData.model_validate(data))
            if "sample_size" in data
            else None
        )

    @strawberry.field
    def preferences_data(self) -> PreferencesView | None:
        data = cast(dict, self.data)
        return (
            cast(Any, PreferencesView).from_pydantic(Preferences.model_validate(data))
            if "minimum_match" in data
            else None
        )

    @classmethod
    def of(cls, entity: Entity):
        return cls(
            id=strawberry.ID(entity.id),
            version=entity.version,
            created_at=entity.created_at.isoformat(),
            updated_at=entity.updated_at.isoformat(),
            data=cast(JSON, entity.data),
        )


@strawberry.type
class Page:
    nodes: list[Record]
    next_cursor: str | None


@strawberry.type
class Identity:
    user_id: str
    tenant_id: str


def service(info: Info) -> Service:
    return info.context["service"]


def one(info: Info, kind: str, key: str) -> Record | None:
    result = service(info).get(kind, key)
    return Record.of(result) if result else None


def page(info: Info, kind: str, first: int, after: str | None) -> Page:
    items, cursor = service(info).page(kind, first, after)
    return Page(nodes=[Record.of(item) for item in items], next_cursor=cursor)


@strawberry.type
class Query(PortalQuery):
    @strawberry.field
    @threaded
    def evidence(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "evidence", first, after)

    @strawberry.field
    @threaded
    def resume_templates(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "resume_templates", first, after)

    @strawberry.field
    @threaded
    def me(self, info: Info) -> Identity:
        p = service(info).p
        return Identity(user_id=p.user_id, tenant_id=p.tenant_id)

    @strawberry.field
    @threaded
    def profile(self, info: Info) -> Record | None:
        return one(info, "profiles", "current")

    @strawberry.field
    @threaded
    def search_preferences(self, info: Info) -> Record | None:
        return one(info, "search_preferences", "current")

    @strawberry.field
    @threaded
    def job(self, info: Info, id: str) -> Record | None:
        return one(info, "jobs", id)

    @strawberry.field
    @threaded
    def jobs(
        self,
        info: Info,
        first: int = 20,
        after: str | None = None,
        filter: JobFilterInput | None = None,
        sort: JobSort = JobSort.ID_ASC,
    ) -> Page:
        if filter is None and sort == JobSort.ID_ASC:
            return page(info, "jobs", first, after)
        rows, cursor = service(info).jobs_page(
            first, after, cast(Any, filter).to_pydantic() if filter else JobFilters(), sort
        )
        return Page(nodes=[Record.of(row) for row in rows], next_cursor=cursor)

    @strawberry.field
    @threaded
    def resume_versions(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "resume_versions", first, after)

    @strawberry.field
    @threaded
    def workflow_runs(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "workflow_runs", first, after)

    @strawberry.field
    @threaded
    def agent_runs(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "agent_runs", first, after)

    @strawberry.field
    @threaded
    def match_assessments(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "match_assessments", first, after)

    @strawberry.field
    @threaded
    def usage(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "usage_events", first, after)

    @strawberry.field
    @threaded
    def market_insights(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "market_insights", first, after)

    @strawberry.field
    @threaded
    def applications(self, info: Info, first: int = 20, after: str | None = None) -> Page:
        return page(info, "applications", first, after)


@strawberry.type
class MutationError:
    code: str
    message: str


@strawberry.type
class MutationResult:
    record: Record | None = None
    error: MutationError | None = None


def execute(fn: Any) -> MutationResult:
    try:
        return MutationResult(record=Record.of(fn()))
    except DomainError as error:
        return MutationResult(error=MutationError(code=error.code, message=error.message))
    except Conflict:
        return MutationResult(
            error=MutationError(code="CONFLICT", message="Resource changed or idempotency conflict")
        )
    except AccountLocked:
        return MutationResult(
            error=MutationError(code="ACCOUNT_LOCKED", message="Account erasure is in progress")
        )
    except (ValidationError, ValueError):
        return MutationResult(
            error=MutationError(code="INVALID_INPUT", message="Input validation failed")
        )
    except Exception:
        raise GraphQLError(
            "Service temporarily unavailable", extensions={"code": "UNAVAILABLE"}
        ) from None


@strawberry.type
class Mutation(PortalMutation):
    @strawberry.mutation
    @threaded
    def update_profile_v2(
        self, info: Info, input: ProfileUpdateInput, expected_version: int
    ) -> MutationResult:
        return execute(
            lambda: service(info).update_profile(
                cast(Any, input).to_pydantic().model_dump(), expected_version
            )
        )

    @strawberry.mutation
    @threaded
    def update_search_preferences_v2(
        self, info: Info, input: SearchPreferencesInput, expected_version: int
    ) -> MutationResult:
        return execute(
            lambda: service(info).update_preferences(
                cast(Any, input).to_pydantic().model_dump(),
                expected_version,
            )
        )

    @strawberry.mutation
    @threaded
    def register_template(self, info: Info, template_id: str) -> MutationResult:
        def register():
            template = service(info).get("resume_templates", template_id)
            if not template:
                raise DomainError(
                    "UPLOAD_REQUIRED",
                    "Upload the original through the authenticated PDF endpoint first",
                )
            return template

        return execute(register)

    @strawberry.mutation
    @threaded
    def update_profile(self, info: Info, input: JSON, expected_version: int) -> MutationResult:
        return execute(
            lambda: service(info).update_profile(
                ProfileInput.model_validate(input).model_dump(),
                expected_version,
            )
        )

    @strawberry.mutation
    @threaded
    def update_search_preferences(
        self, info: Info, input: JSON, expected_version: int
    ) -> MutationResult:
        return execute(
            lambda: service(info).update_preferences(
                Preferences.model_validate(input).model_dump(),
                expected_version,
            )
        )

    @strawberry.mutation
    @threaded
    def import_job_description(self, info: Info, input: JSON) -> MutationResult:
        def create():
            data = JobInput.model_validate(input).model_dump()
            digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            return service(info).save(
                "jobs",
                digest,
                {
                    **data,
                    "status": "unknown",
                    "salary": None,
                    "source": "manual",
                    "content_hash": digest,
                    "verified_at": None,
                    "trust": "untrusted_source_data",
                    "archived": False,
                    "work_mode": "unknown",
                    "search_tokens": search_tokens(f"{data['title']} {data.get('company') or ''}"),
                },
            )

        return execute(create)

    @strawberry.mutation
    @threaded
    def start_search(self, info: Info, idempotency_key: str) -> MutationResult:
        return execute(lambda: service(info).enqueue("search", idempotency_key))

    @strawberry.mutation
    @threaded
    def import_job_url(self, info: Info, url: str, idempotency_key: str) -> MutationResult:
        return execute(
            lambda: service(info).enqueue("import_url", idempotency_key, {"url": validate_url(url)})
        )

    @strawberry.mutation
    @threaded
    def request_match(self, info: Info, job_id: str, idempotency_key: str) -> MutationResult:
        return execute(lambda: service(info).enqueue("match", idempotency_key, job_id=job_id))

    @strawberry.mutation
    @threaded
    def request_resume(self, info: Info, job_id: str, idempotency_key: str) -> MutationResult:
        return execute(lambda: service(info).request_resume(job_id, idempotency_key))

    @strawberry.mutation
    @threaded
    def request_resume_v2(
        self, info: Info, job_id: str, template_id: str, idempotency_key: str
    ) -> MutationResult:
        return execute(lambda: service(info).request_resume(job_id, idempotency_key, template_id))

    @strawberry.mutation
    @threaded
    def cancel_run(self, info: Info, run_id: str, expected_version: int) -> MutationResult:
        return execute(lambda: service(info).run_action(run_id, "cancel", expected_version))

    @strawberry.mutation
    @threaded
    def retry_run(self, info: Info, run_id: str, expected_version: int) -> MutationResult:
        return execute(lambda: service(info).run_action(run_id, "retry", expected_version))

    @strawberry.mutation
    @threaded
    def update_application_status(
        self,
        info: Info,
        job_id: str,
        status: str,
        expected_version: int,
        manually_confirmed: bool = False,
    ) -> MutationResult:
        return execute(
            lambda: service(info).application_status(
                job_id, ApplicationStatus(status), manually_confirmed, expected_version
            )
        )

    @strawberry.mutation
    @threaded
    def archive_job(self, info: Info, job_id: str, expected_version: int) -> MutationResult:
        def archive():
            job = service(info).get("jobs", job_id)
            if not job:
                raise DomainError("NOT_FOUND", "Job not found")
            return service(info).save(
                "jobs", job_id, {**job.data, "archived": True}, expected_version
            )

        return execute(archive)

    @strawberry.mutation
    @threaded
    def approve_resume(
        self, info: Info, resume_version_id: str, expected_version: int
    ) -> MutationResult:
        from career.resumes import approve_resume

        return execute(lambda: approve_resume(service(info), resume_version_id, expected_version))

    @strawberry.mutation
    @threaded
    def delete_data(
        self, info: Info, idempotency_key: str, confirmed: bool = False
    ) -> MutationResult:
        def enqueue():
            if not confirmed:
                raise DomainError("CONFIRMATION_REQUIRED", "Confirm deletion")
            from career.privacy import Privacy

            return Privacy(service(info)).request("erase", idempotency_key)

        return execute(enqueue)


class RedactedSchema(strawberry.Schema):
    def process_errors(self, errors, execution_context=None):
        # Strawberry's default logger includes resolver tracebacks and source data.
        for error in errors:
            if error.original_error and not isinstance(error.original_error, GraphQLError):
                error.message = "Request failed"
                error.extensions = {"code": "REQUEST_FAILED"}


schema = RedactedSchema(
    query=Query,
    mutation=Mutation,
    extensions=[
        QueryBudget,
        lambda: QueryDepthLimiter(max_depth=8),
        lambda: MaxAliasesLimiter(max_alias_count=20),
        lambda: MaxTokensLimiter(max_token_count=2000),
    ],
)
