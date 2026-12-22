"""Application logic for API keys.

Owns secret generation, hashing, revocation and verification. The stored
hash never leaves this layer.
"""

import hashlib
import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey
from app.repositories.api_key import ApiKeyRepository
from app.schemas.api_key import ApiKeyCreate, ApiKeyCreated, ApiKeyRead

KEY_PREFIX = "sk-sluice-"
SECRET_BYTES = 32
DISPLAY_CHARS = 6


class ApiKeyNotFoundError(Exception):
    def __init__(self, key_id: int):
        super().__init__(f"api key not found: {key_id}")
        self.key_id = key_id


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def generate_key() -> tuple[str, str, str]:
    """Return (raw_key, key_prefix, key_hash)."""
    secret = secrets.token_urlsafe(SECRET_BYTES)
    raw_key = f"{KEY_PREFIX}{secret}"
    prefix = f"{KEY_PREFIX}{secret[:DISPLAY_CHARS]}"
    return raw_key, prefix, hash_key(raw_key)


class ApiKeyService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = ApiKeyRepository(session)

    async def create_key(self, data: ApiKeyCreate) -> ApiKeyCreated:
        raw_key, prefix, key_hash = generate_key()
        entry = await self.repo.create(data.name, prefix, key_hash)
        return ApiKeyCreated(
            id=entry.id,
            name=entry.name,
            key_prefix=entry.key_prefix,
            created_at=entry.created_at,
            revoked_at=entry.revoked_at,
            key=raw_key,
        )

    async def list_keys(self, limit: int = 100, offset: int = 0) -> list[ApiKeyRead]:
        return [
            ApiKeyRead.model_validate(e) for e in await self.repo.list(limit, offset)
        ]

    async def revoke_key(self, key_id: int) -> None:
        entry = await self.repo.get(key_id)
        if entry is None:
            raise ApiKeyNotFoundError(key_id)
        await self.repo.revoke(entry)

    async def verify_key(self, raw_key: str) -> ApiKey | None:
        """Return the matching active key, or None if unknown or revoked."""
        entry = await self.repo.get_by_hash(hash_key(raw_key))
        if entry is None or entry.revoked_at is not None:
            return None
        return entry
