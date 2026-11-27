import os
import sys
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AV_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    project_id: str = "your-gcp-project-id"
    firestore_database: str = "(default)"
    namespace: Literal["staging", "production"] = "staging"
    storage_bucket: str = ""
    allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    kill_switch: bool = True
    requests_per_minute: int = Field(default=60, ge=1, le=1000)
    max_upload_bytes: int = 10 * 1024 * 1024
    max_body_bytes: int = 12 * 1024 * 1024
    max_pending_runs: int = Field(default=50, ge=1, le=100)
    max_concurrent_runs: int = Field(default=4, ge=1, le=20)
    max_tokens_per_run: int = Field(default=64000, ge=1, le=100000)
    daily_token_limit: int = Field(default=2000000, ge=1)
    daily_estimated_cost_limit_usd: float = Field(default=5, gt=0)
    daily_llm_call_limit: int = Field(default=300, ge=1)
    global_daily_llm_call_limit: int = Field(default=2000, ge=1)
    global_daily_token_limit: int = Field(default=10000000, ge=1)
    global_daily_estimated_cost_limit_usd: float = Field(default=10, gt=0)
    llm_call_cost_reservation_usd: float = Field(default=0.02, gt=0)
    llm_reservation_usd_per_million_tokens: float = Field(default=3, gt=0)
    lease_seconds: int = Field(default=120, ge=30, le=900)
    worker_audience: str = ""
    worker_emails: list[str] = Field(default_factory=list)
    work_signing_secret: SecretStr = SecretStr("")
    tasks_location: str = ""
    tasks_queue: str = ""
    worker_url: str = ""
    tasks_service_account: str = ""
    tasks_audience: str = ""
    signing_service_account: str = ""
    require_pdf_sandbox: bool = sys.platform == "linux"

    @model_validator(mode="after")
    def production_guardrails(self):
        if self.namespace == "production":
            if not self.require_pdf_sandbox or any(
                os.environ.get(key)
                for key in (
                    "FIRESTORE_EMULATOR_HOST",
                    "FIREBASE_AUTH_EMULATOR_HOST",
                    "STORAGE_EMULATOR_HOST",
                )
            ):
                raise ValueError("Production requires PDF sandbox and real provider endpoints")
            if "*" in self.allowed_origins or any(
                not origin.startswith("https://") for origin in self.allowed_origins
            ):
                raise ValueError("Production requires explicit HTTPS CORS origins")
        return self
