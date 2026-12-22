from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SnapshotVersion(BaseModel):
    version: str
    version_id: int
    ready: bool


class SnapshotModel(BaseModel):
    id: str
    model_id: int
    versions: list[SnapshotVersion]


class SnapshotDeployment(BaseModel):
    deployment_id: int
    model_id: int
    version_id: int
    model: str
    model_version: str
    runtime: str
    worker_endpoint: str
    # Operations this worker can serve: chat, embeddings, or both.
    capabilities: list[str] = Field(default_factory=lambda: ["chat"])
    # llama.cpp worker alias, when it differs from the public model id.
    upstream_model: str | None = None


class RoutingSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: str
    generated_at: datetime
    models: list[SnapshotModel] = Field(default_factory=list)
    deployments: list[SnapshotDeployment] = Field(default_factory=list)
