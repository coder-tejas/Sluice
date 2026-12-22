from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.usage import UsageRecord


@dataclass(frozen=True)
class UsageFilters:
    start: datetime | None = None
    end: datetime | None = None
    model: str | None = None
    deployment_id: int | None = None
    api_key_id: int | None = None
    model_version_id: int | None = None
    outcome: str | None = None
    usage_status: str | None = None


def _apply(statement, filters: UsageFilters):
    if filters.start is not None:
        statement = statement.where(UsageRecord.started_at >= filters.start)
    if filters.end is not None:
        statement = statement.where(UsageRecord.started_at < filters.end)
    if filters.model is not None:
        statement = statement.where(UsageRecord.requested_model == filters.model)
    if filters.deployment_id is not None:
        statement = statement.where(UsageRecord.deployment_id == filters.deployment_id)
    if filters.api_key_id is not None:
        statement = statement.where(UsageRecord.api_key_id == filters.api_key_id)
    if filters.model_version_id is not None:
        statement = statement.where(
            UsageRecord.model_version_id == filters.model_version_id
        )
    if filters.outcome is not None:
        statement = statement.where(UsageRecord.outcome == filters.outcome)
    if filters.usage_status is not None:
        statement = statement.where(UsageRecord.usage_status == filters.usage_status)
    return statement


class UsageRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, **fields) -> UsageRecord:
        entry = UsageRecord(**fields)
        self.session.add(entry)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def get_by_request_id(self, request_id: str) -> UsageRecord | None:
        result = await self.session.execute(
            select(UsageRecord).where(UsageRecord.request_id == request_id)
        )
        return result.scalar_one_or_none()

    async def list(
        self,
        filters: UsageFilters,
        limit: int = 100,
        offset: int = 0,
    ) -> list[UsageRecord]:
        statement = _apply(select(UsageRecord), filters)
        result = await self.session.execute(
            statement.order_by(UsageRecord.id).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def summary(self, filters: UsageFilters) -> dict[str, int]:
        def count_where(condition):
            return func.count().filter(condition)

        statement = _apply(
            select(
                func.count().label("request_count"),
                count_where(UsageRecord.outcome == "success").label("success_count"),
                count_where(UsageRecord.outcome != "success").label("failed_count"),
                count_where(UsageRecord.streaming.is_(True)).label("streaming_count"),
                count_where(UsageRecord.usage_status == "complete").label(
                    "complete_count"
                ),
                count_where(UsageRecord.usage_status == "unavailable").label(
                    "unavailable_count"
                ),
                count_where(UsageRecord.usage_status == "incomplete").label(
                    "incomplete_count"
                ),
                func.coalesce(func.sum(UsageRecord.prompt_tokens), 0).label(
                    "prompt_tokens"
                ),
                func.coalesce(func.sum(UsageRecord.completion_tokens), 0).label(
                    "completion_tokens"
                ),
                func.coalesce(func.sum(UsageRecord.total_tokens), 0).label(
                    "total_tokens"
                ),
            ),
            filters,
        )
        row = (await self.session.execute(statement)).one()
        return {key: int(value or 0) for key, value in row._mapping.items()}
