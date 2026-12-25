from functools import lru_cache

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SLUICE_", env_file=".env", extra="ignore"
    )
    app_name: str = "Sluice"
    app_version: str = "0.1.0"
    version: str = "0.1.0"
    environment: str = "dev"
    log_level: str = "INFO"
    api_version: str = "v1"
    database_url: PostgresDsn
    worker_health_timeout: float = 5.0
    runtime_start_timeout: float = 600.0
    # Shared secret for router -> control-plane usage ingestion. Empty
    # disables the ingestion endpoint.
    internal_token: str = ""
    # Artifact storage. S3 is the production backend; SeaweedFS/MinIO use the
    # same interface. The local backend is for deterministic tests.
    artifact_backend: str = "local"
    artifact_bucket: str = "sluice-artifacts"
    artifact_s3_endpoint: str | None = None
    artifact_s3_public_endpoint: str | None = None
    artifact_s3_region: str = "us-east-1"
    artifact_s3_access_key: str | None = None
    artifact_s3_secret_key: str | None = None
    artifact_local_path: str = "/tmp/sluice-artifacts"
    artifact_max_size_bytes: int = 20 * 1024 * 1024 * 1024
    artifact_upload_ttl_seconds: int = 3600
    artifact_max_active_uploads: int = 20
    artifact_multipart_threshold_bytes: int = 64 * 1024 * 1024
    artifact_part_size_bytes: int = 16 * 1024 * 1024
    artifact_max_parts: int = 10000
    artifact_storage_quota_bytes: int = 100 * 1024 * 1024 * 1024
    artifact_verify_concurrency: int = 2
    artifact_verify_timeout_seconds: float = 600.0
    artifact_presign_ttl_seconds: int = 900


@lru_cache
def get_settings() -> Settings:
    return Settings()
