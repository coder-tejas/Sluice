from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.deployment import Deployment
from app.models.model_version import ModelVersion

INTERRUPTED_STATES = ("starting", "stopping")


class DeploymentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        name: str,
        model_version_id: int,
        runtime: str,
        worker_endpoint: str,
        runtime_config: dict[str, Any],
    ) -> Deployment:
        entry = Deployment(
            name=name,
            model_version_id=model_version_id,
            runtime=runtime,
            worker_endpoint=worker_endpoint,
            runtime_config=runtime_config,
        )
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get(self, deployment_id: int) -> Deployment | None:
        return await self.session.get(Deployment, deployment_id)

    async def get_for_update(self, deployment_id: int) -> Deployment | None:
        result = await self.session.execute(
            select(Deployment).where(Deployment.id == deployment_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Deployment | None:
        result = await self.session.execute(
            select(Deployment).where(Deployment.name == name)
        )
        return result.scalar_one_or_none()

    async def list(
        self,
        limit: int = 100,
        offset: int = 0,
        model_version_id: int | None = None,
        observed_state: str | None = None,
    ) -> list[Deployment]:
        query = select(Deployment)
        if model_version_id is not None:
            query = query.where(Deployment.model_version_id == model_version_id)
        if observed_state is not None:
            query = query.where(Deployment.observed_state == observed_state)
        result = await self.session.execute(
            query.order_by(Deployment.id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def save(self, entry: Deployment) -> Deployment:
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def delete(self, entry: Deployment) -> None:
        await self.session.delete(entry)
        await self.session.commit()

    async def fail_interrupted(self, reason: str) -> int:
        """Mark transitions abandoned by a control-plane restart as failed."""
        result = await self.session.execute(
            update(Deployment)
            .where(Deployment.observed_state.in_(INTERRUPTED_STATES))
            .values(
                observed_state="failed",
                failure_reason=reason,
                updated_at=func.now(),
            )
        )
        await self.session.commit()
        return result.rowcount or 0

    async def exists_for_model(self, model_id: int) -> bool:
        result = await self.session.execute(
            select(Deployment.id)
            .join(ModelVersion, Deployment.model_version_id == ModelVersion.id)
            .where(ModelVersion.model_id == model_id)
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def exists_for_version(self, version_id: int) -> bool:
        result = await self.session.execute(
            select(Deployment.id)
            .where(Deployment.model_version_id == version_id)
            .limit(1)
        )
        return result.scalar_one_or_none() is not None
