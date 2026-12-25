from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DeploymentRuntime = Literal["llama_cpp_external", "llama_cpp_managed", "vllm"]
DesiredState = Literal["ready", "stopped"]
ObservedState = Literal["pending", "starting", "ready", "stopping", "stopped", "failed"]


class DeploymentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    model_version_id: int = Field(gt=0)
    runtime: DeploymentRuntime
    worker_endpoint: str = Field(min_length=1, max_length=512)
    runtime_config: dict[str, Any] = Field(default_factory=dict)


class DeploymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    model_version_id: int
    runtime: DeploymentRuntime
    desired_state: DesiredState
    observed_state: ObservedState
    worker_endpoint: str
    runtime_config: dict[str, Any]
    failure_reason: str | None
    last_health_check_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DeploymentStatus(BaseModel):
    id: int
    desired_state: DesiredState
    observed_state: ObservedState
    worker_endpoint: str
    worker_healthy: bool
    health_error: str | None
    last_health_check_at: datetime | None
    failure_reason: str | None
