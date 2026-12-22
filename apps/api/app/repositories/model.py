from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.model import Model
from app.models.model_version import ModelVersion


class ModelRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        name: str,
        slug: str,
        description: str | None,
        model_type: str,
    ) -> Model:
        entry = Model(
            name=name,
            slug=slug,
            description=description,
            model_type=model_type,
        )
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get_by_slug(self, slug: str) -> Model | None:
        result = await self.session.execute(select(Model).where(Model.slug == slug))
        return result.scalar_one_or_none()

    async def list(self, limit: int = 100, offset: int = 0) -> list[Model]:
        result = await self.session.execute(
            select(Model).order_by(Model.id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def update(
        self, entry: Model, name: str, description: str | None
    ) -> Model:
        entry.name = name
        entry.description = description
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def delete(self, entry: Model) -> None:
        await self.session.delete(entry)
        await self.session.commit()


class ModelVersionRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        model_id: int,
        version: str,
        runtime: str,
        artifact_uri: str,
        runtime_config: dict[str, Any],
    ) -> ModelVersion:
        entry = ModelVersion(
            model_id=model_id,
            version=version,
            runtime=runtime,
            artifact_uri=artifact_uri,
            runtime_config=runtime_config,
        )
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get_by_id(self, version_id: int) -> ModelVersion | None:
        return await self.session.get(ModelVersion, version_id)

    async def get(self, model_id: int, version: str) -> ModelVersion | None:
        result = await self.session.execute(
            select(ModelVersion).where(
                ModelVersion.model_id == model_id,
                ModelVersion.version == version,
            )
        )
        return result.scalar_one_or_none()

    async def list_for_model(
        self, model_id: int, limit: int = 100, offset: int = 0
    ) -> list[ModelVersion]:
        result = await self.session.execute(
            select(ModelVersion)
            .where(ModelVersion.model_id == model_id)
            .order_by(ModelVersion.id)
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def delete(self, entry: ModelVersion) -> None:
        await self.session.delete(entry)
        await self.session.commit()
