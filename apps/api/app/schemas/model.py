from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ModelType = Literal["traditional_ml", "llm", "embedding"]
Runtime = Literal["sklearn", "vllm"]

SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$"
VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"


class ModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    # Derived from the name when omitted.
    slug: str | None = Field(default=None, max_length=128, pattern=SLUG_PATTERN)
    description: str | None = Field(default=None, max_length=4096)
    model_type: ModelType


class ModelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=4096)


class ModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str | None
    model_type: ModelType
    created_at: datetime


class ModelVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=64, pattern=VERSION_PATTERN)
    runtime: Runtime
    # Required: a version without an artifact is not deployable (O3).
    artifact_uri: str = Field(min_length=1, max_length=2048)
    runtime_config: dict[str, Any] = Field(default_factory=dict)


class ModelVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    model_id: int
    version: str
    runtime: Runtime
    artifact_uri: str
    runtime_config: dict[str, Any]
    created_at: datetime
