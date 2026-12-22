from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

UsageStatus = Literal["complete", "unavailable", "incomplete"]
Outcome = Literal[
    "success",
    "upstream_error",
    "timeout",
    "client_disconnect",
    "internal_error",
]


class UsageEventIn(BaseModel):
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    api_key_id: int | None = Field(default=None, gt=0)
    requested_model: str = Field(min_length=1, max_length=128)
    model_version_id: int | None = Field(default=None, gt=0)
    deployment_id: int | None = Field(default=None, gt=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    usage_status: UsageStatus
    streaming: bool
    outcome: Outcome
    status_code: int | None = Field(default=None, ge=100, le=599)
    started_at: datetime
    completed_at: datetime
    duration_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_usage_shape(self):
        tokens = (self.prompt_tokens, self.completion_tokens, self.total_tokens)
        if self.usage_status == "complete":
            if any(value is None for value in tokens):
                raise ValueError(
                    "complete usage requires prompt, completion and total tokens"
                )
            if self.total_tokens != self.prompt_tokens + self.completion_tokens:
                raise ValueError(
                    "total_tokens must equal prompt_tokens + completion_tokens"
                )
        elif any(value is not None for value in tokens):
            raise ValueError(
                "token counts must be null unless usage_status is complete"
            )
        if self.completed_at < self.started_at:
            raise ValueError("completed_at must not precede started_at")
        return self


class UsageRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: str
    api_key_id: int | None
    requested_model: str
    model_version_id: int | None
    deployment_id: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    usage_status: UsageStatus
    streaming: bool
    outcome: Outcome
    status_code: int | None
    started_at: datetime
    completed_at: datetime
    duration_ms: int
    created_at: datetime


class UsageIngestResult(BaseModel):
    record: UsageRecordRead
    duplicate: bool


class UsageSummary(BaseModel):
    request_count: int
    success_count: int
    failed_count: int
    streaming_count: int
    complete_count: int
    unavailable_count: int
    incomplete_count: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    start: datetime | None
    end: datetime | None


def utcnow() -> datetime:
    return datetime.now(UTC)
