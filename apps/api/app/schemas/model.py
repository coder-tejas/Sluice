from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ModelType = Literal[
    "llm",
    "slm",
    "embedding",
    "reranking",
    "vision",
    "object_detection",
    "segmentation",
    "image_generation",
    "audio_generation",
    "speech_recognition",
    "text_to_speech",
    "multimodal",
    "time_series",
    "classification",
    "regression",
    "recommendation",
    "traditional_ml",
    "custom",
]

SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$"
VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
TASK_PATTERN = r"^[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?$"
FORMAT_PATTERN = r"^[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?$"
CHECKSUM_PATTERN = r"^(sha256:)?[0-9a-fA-F]{64}$"


def derive_task(model_type: str) -> str:
    return {
        "llm": "text-generation",
        "slm": "text-generation",
        "embedding": "embeddings",
        "reranking": "reranking",
        "classification": "tabular-classification",
        "regression": "tabular-regression",
        "traditional_ml": "tabular",
    }.get(model_type, "custom")


class ModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    # Derived from the name when omitted.
    slug: str | None = Field(default=None, max_length=128, pattern=SLUG_PATTERN)
    description: str | None = Field(default=None, max_length=4096)
    model_type: ModelType
    # Derived from model_type when omitted; extensible task vocabulary.
    task: str | None = Field(default=None, max_length=64, pattern=TASK_PATTERN)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=4096)


class ModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    name: str
    slug: str
    description: str | None
    model_type: ModelType
    task: str
    metadata: dict[str, Any] = Field(validation_alias="metadata_json")
    created_at: datetime


class ModelVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=64, pattern=VERSION_PATTERN)
    # Registry-time runtime hint retained for compatibility with M4-M11.
    runtime: Literal["sklearn", "vllm"]
    # Exactly one of artifact_id (managed/verified) or artifact_uri (external)
    # is required; a version without an artifact is not deployable (O3).
    artifact_uri: str | None = Field(default=None, min_length=1, max_length=2048)
    artifact_id: int | None = Field(default=None, gt=0)
    # Derived from the artifact URI when omitted.
    artifact_format: str | None = Field(
        default=None, max_length=32, pattern=FORMAT_PATTERN
    )
    artifact_checksum: str | None = Field(
        default=None, max_length=128, pattern=CHECKSUM_PATTERN
    )
    artifact_size_bytes: int | None = Field(default=None, ge=0)
    runtime_config: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("artifact_checksum")
    @classmethod
    def _normalize_checksum(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower()
        return value if value.startswith("sha256:") else f"sha256:{value}"

    @model_validator(mode="after")
    def _one_artifact_source(self):
        if (self.artifact_id is None) == (self.artifact_uri is None):
            raise ValueError("provide exactly one of artifact_id or artifact_uri")
        return self


class ModelVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    model_id: int
    version: str
    runtime: Literal["sklearn", "vllm"]
    artifact_uri: str
    artifact_id: int | None
    artifact_format: str
    artifact_checksum: str | None
    artifact_size_bytes: int | None
    runtime_config: dict[str, Any]
    metadata: dict[str, Any] = Field(validation_alias="metadata_json")
    created_at: datetime
