"""Concurrent and failure-path ingestion against real PostgreSQL."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.schemas.usage import UsageEventIn
from app.services.usage import UsageConflictError, UsageService
from tests.integration.conftest import make_session_factory


def _url() -> str:
    return str(get_settings().database_url).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


def _event(request_id: str, tokens: int = 15) -> UsageEventIn:
    now = datetime.now(UTC)
    return UsageEventIn(
        request_id=request_id,
        requested_model="qwen2.5-0.5b-instruct",
        usage_status="complete",
        streaming=False,
        outcome="success",
        status_code=200,
        prompt_tokens=tokens - 5,
        completion_tokens=5,
        total_tokens=tokens,
        started_at=now,
        completed_at=now + timedelta(milliseconds=50),
        duration_ms=50,
    )


async def _race_ingest(events):
    first, second = events
    engine, factory = make_session_factory(_url())
    try:
        async with factory() as s1, factory() as s2:
            results = await asyncio.gather(
                UsageService(s1).ingest(first),
                UsageService(s2).ingest(second),
                return_exceptions=True,
            )
        return results
    finally:
        await engine.dispose()


def test_concurrent_identical_ingestion_is_idempotent():
    request_id = f"req-{uuid.uuid4().hex}"

    event = _event(request_id)
    results = asyncio.run(_race_ingest((event, event)))

    assert not [r for r in results if isinstance(r, Exception)], results
    assert {r.duplicate for r in results} == {False, True}
    assert results[0].record.id == results[1].record.id


def test_concurrent_conflicting_ingestion_keeps_first_record():
    request_id = f"req-{uuid.uuid4().hex}"

    first = _event(request_id, 15)
    second = first.model_copy(update={"total_tokens": 16, "completion_tokens": 6})
    results = asyncio.run(_race_ingest((first, second)))

    wins = [r for r in results if not isinstance(r, Exception)]
    conflicts = [r for r in results if isinstance(r, UsageConflictError)]
    assert len(wins) == 1
    assert len(conflicts) == 1
    assert wins[0].record.total_tokens in {15, 16}
