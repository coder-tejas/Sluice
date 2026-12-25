from pydantic import BaseModel


class RuntimeRead(BaseModel):
    name: str
    manages_processes: bool
    tasks: list[str]
    artifact_formats: list[str]
    protocols: list[str]
    hardware: list[str]
    bundle_artifacts: bool
    supports_streaming: bool
    supports_batch: bool
    config_schema: dict
