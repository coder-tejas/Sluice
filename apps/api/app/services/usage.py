"""Usage ledger: idempotent ingestion and PostgreSQL aggregation.

Ingestion is first-write-wins. A retry with the same request id and identical
data is acknowledged; a conflicting event is rejected and never overwrites the
record already stored.
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.usage import UsageRecord
from app.repositories.usage import UsageFilters, UsageRepository
from app.schemas.usage import (
    UsageEventIn,
    UsageIngestResult,
    UsageRecordRead,
    UsageSummary,
)

COMPARED_FIELDS = (
    "api_key_id",
    "requested_model",
    "model_version_id",
    "deployment_id",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "usage_status",
    "streaming",
    "outcome",
    "status_code",
    "started_at",
    "completed_at",
    "duration_ms",
)


class UsageConflictError(Exception):
    def __init__(self, request_id: str):
        super().__init__(f"usage event conflicts with an existing record: {request_id}")
        self.request_id = request_id


class UsageValidationError(Exception):
    pass


def _same_event(existing: UsageRecord, incoming: UsageEventIn) -> bool:
    return all(
        getattr(existing, field) == getattr(incoming, field)
        for field in COMPARED_FIELDS
    )


class UsageService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = UsageRepository(session)

    async def ingest(self, event: UsageEventIn) -> UsageIngestResult:
        existing = await self.repo.get_by_request_id(event.request_id)
        if existing is not None:
            return self._duplicate_or_conflict(existing, event)

        fields = event.model_dump()
        try:
            entry = await self.repo.create(**fields)
        except IntegrityError:
            # Either a concurrent insert of the same request id won, or an
            # attribution id disappeared between validation and insert.
            await self.session.rollback()
            existing = await self.repo.get_by_request_id(event.request_id)
            if existing is not None:
                return self._duplicate_or_conflict(existing, event)
            fields["api_key_id"] = None
            fields["model_version_id"] = None
            fields["deployment_id"] = None
            entry = await self.repo.create(**fields)
        return UsageIngestResult(
            record=UsageRecordRead.model_validate(entry), duplicate=False
        )

    def _duplicate_or_conflict(
        self, existing: UsageRecord, event: UsageEventIn
    ) -> UsageIngestResult:
        if _same_event(existing, event):
            return UsageIngestResult(
                record=UsageRecordRead.model_validate(existing), duplicate=True
            )
        raise UsageConflictError(event.request_id)

    async def list(
        self,
        filters: UsageFilters,
        limit: int = 100,
        offset: int = 0,
    ) -> list[UsageRecordRead]:
        self._validate_range(filters)
        entries = await self.repo.list(filters, limit, offset)
        return [UsageRecordRead.model_validate(entry) for entry in entries]

    async def summary(self, filters: UsageFilters) -> UsageSummary:
        self._validate_range(filters)
        row = await self.repo.summary(filters)
        return UsageSummary(**row, start=filters.start, end=filters.end)

    @staticmethod
    def _validate_range(filters: UsageFilters) -> None:
        if (
            filters.start is not None
            and filters.end is not None
            and filters.start >= filters.end
        ):
            raise UsageValidationError("start must be earlier than end")
