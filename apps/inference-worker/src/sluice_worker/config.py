from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SLUICE_WORKER_", env_file=".env", extra="ignore"
    )
    control_plane_url: str = "http://api:8000"
    internal_token: str = ""
    cache_dir: Path = Path("/var/cache/sluice/models")
    max_cache_bytes: int | None = Field(default=None, ge=1)
    min_free_bytes: int = Field(default=64 * 1024 * 1024, ge=0)
    download_timeout_seconds: float = 600.0
    start_timeout_seconds: float = 600.0
    stop_timeout_seconds: float = 15.0
    llama_cpp_bin: str = "/opt/llama/llama-server"
    vllm_bin: str = "vllm"
    port: int = 8090
    log_level: str = "info"


@lru_cache
def get_settings() -> WorkerSettings:
    return WorkerSettings()
