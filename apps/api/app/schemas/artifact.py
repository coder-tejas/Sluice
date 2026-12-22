from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FORMAT_PATTERN = r"^[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?$"
CHECKSUM_PATTERN = r"^(sha256:)?[0-9a-fA-F]{64}$"

ArtifactStatus = Literal[
    "pending", "uploading", "verifying", "ready", "failed", "deleting"
]
ArtifactKind = Literal["single", "bundle"]


class ArtifactFileSpec(BaseModel):
    path: str = Field(min_length=1, max_length=512)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=CHECKSUM_PATTERN)


class ArtifactUploadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    artifact_format: str = Field(max_length=32, pattern=FORMAT_PATTERN)
    # Single-file uploads may omit `files`; bundles must list every file.
    files: list[ArtifactFileSpec] | None = None
    size_bytes: int | None = Field(default=None, ge=0)
    sha256: str | None = Field(default=None, pattern=CHECKSUM_PATTERN)
    multipart: bool = False


class ArtifactUploadFileRead(BaseModel):
    path: str
    size_bytes: int
    sha256: str
    upload_type: Literal["single", "multipart"]
    url: str | None = None
    parts: list[dict] | None = None


class ArtifactUploadRead(BaseModel):
    upload_id: str
    artifact_id: int
    status: str
    expires_at: datetime
    files: list[ArtifactUploadFileRead]


class ArtifactUploadComplete(BaseModel):
    parts: list[dict] | None = None


class ArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: ArtifactKind
    artifact_format: str
    status: ArtifactStatus
    sha256: str | None
    size_bytes: int
    manifest: list[dict]
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


class ArtifactDownload(BaseModel):
    artifact_id: int
    expires_in: int
    files: list[dict]
