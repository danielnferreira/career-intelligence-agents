from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="after")
    @classmethod
    def normalize_utc(cls, value):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                raise ValueError("Timezone-aware UTC timestamps required")
            return value.astimezone(UTC)
        return value


class Principal(StrictModel):
    user_id: str
    tenant_id: str


class ProfileInput(StrictModel):
    display_name: str = Field(min_length=1, max_length=200)
    locale: Literal["pt-BR", "en"] = "pt-BR"
    summary: str = Field(default="", max_length=10000)
    consent_version: str = Field(min_length=1, max_length=100)


class Preferences(StrictModel):
    region: str = "BR"
    hybrid_city: str = Field(default="Niterói - RJ", max_length=200)
    auto_draft_opt_in: bool = False
    retention_days: int = Field(default=180, ge=30, le=730)
    modalities: list[Literal["remote", "hybrid", "onsite"]] = Field(
        default=["remote"], max_length=3
    )
    minimum_match: int = Field(default=80, ge=0, le=100)
    roles: list[str] = Field(
        default_factory=lambda: [
            "Senior IT Project Manager",
            "Technical Program Manager",
            "Delivery Manager",
            "AI Project Manager",
            "Program Manager",
            "PMO",
            "Agile Delivery Lead",
        ],
        max_length=30,
    )
    timezone: Literal["America/Sao_Paulo"] = "America/Sao_Paulo"
    schedule: Literal["0 9 * * 1-5"] = "0 9 * * 1-5"
    schedule_enabled: bool = False
    excluded_sources: list[str] = Field(default_factory=lambda: ["linkedin"])


class JobInput(StrictModel):
    title: str = Field(min_length=1, max_length=300)
    company: str | None = Field(default=None, max_length=300)
    description: str = Field(min_length=30, max_length=100000)


class ApplicationStatus(StrEnum):
    FOUND = "found"
    SELECTED = "selected"
    PREPARING = "resume_preparing"
    READY = "ready"
    SENT = "sent_manually"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class WorkerEvent(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    tenant_id: str
    user_id: str
    job_id: str | None = None
    profile_version: int | None = None
    resume_version_id: str | None = None
    run_id: str
    operation: Literal["search", "import_url", "match", "resume", "delete_data"]
    correlation_id: str
    idempotency_key: str
    created_at: datetime = Field(default_factory=now)
    max_attempts: int = Field(default=3, ge=1, le=5)
    payload: dict[str, Any] = Field(default_factory=dict)


class Entity(StrictModel):
    id: str = Field(default_factory=new_id)
    version: int = Field(default=1, ge=1)
    created_at: AwareDatetime = Field(default_factory=now)
    updated_at: AwareDatetime = Field(default_factory=now)
    data: dict[str, Any] = Field(default_factory=dict)
