from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey


class ApiKeyRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, name: str, key_prefix: str, key_hash: str) -> ApiKey:
        entry = ApiKey(name=name, key_prefix=key_prefix, key_hash=key_hash)
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get(self, key_id: int) -> ApiKey | None:
        return await self.session.get(ApiKey, key_id)

    async def get_by_hash(self, key_hash: str) -> ApiKey | None:
        result = await self.session.execute(
            select(ApiKey).where(ApiKey.key_hash == key_hash)
        )
        return result.scalar_one_or_none()

    async def list(self, limit: int = 100, offset: int = 0) -> list[ApiKey]:
        result = await self.session.execute(
            select(ApiKey).order_by(ApiKey.id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def revoke(self, entry: ApiKey) -> None:
        entry.revoked_at = datetime.now(UTC)
        await self.session.commit()
        await self.session.refresh(entry)
