from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SLUICE_", extra="ignore")

    # CPU generation is slow; a 256-token completion can take ~10s.
    upstream_timeout: float = 300.0
    control_plane_url: str = "http://api:8000"
    routing_refresh_interval: float = 10.0
    routing_refresh_timeout: float = 3.0
    routing_max_age: float = 60.0
    routing_cooldown: float = 5.0
    routing_max_attempts: int = 2
    auth_cache_ttl: float = 30.0
    auth_timeout: float = 2.0
    # Shared secret for usage ingestion. Empty disables accounting delivery.
    internal_token: str = ""
    accounting_queue_size: int = 1000
    accounting_max_attempts: int = 3
    accounting_shutdown_timeout: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
