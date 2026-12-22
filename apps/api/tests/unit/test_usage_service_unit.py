"""Usage ingestion logic with mocked persistence."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.models.usage import UsageRecord
from app.repositories.usage import UsageFilters
from app.schemas.usage import UsageEventIn
from app.services.usage import (
    UsageConflictError,
    UsageService,
    UsageValidationError,
)


def run(coro):
    return asyncio.run(coro)


def _event(**overrides) -> UsageEventIn:
    now = datetime.now(UTC)
    fields = {
        "request_id": "req-0123456789",
        "requested_model": "model",
        "usage_status": "complete",
        "streaming": False,
        "outcome": "success",
        "status_code": 200,
        "prompt_tokens": 3,
        "completion_tokens": 2,
        "total_tokens": 5,
        "started_at": now,
        "completed_at": now + timedelta(milliseconds=10),
        "duration_ms": 10,
    }
    fields.update(overrides)
    return UsageEventIn(**fields)


def _record(event: UsageEventIn, **overrides) -> UsageRecord:
    fields = event.model_dump()
    fields.update({"id": 1, "created_at": datetime.now(UTC)})
    fields.update(overrides)
    return UsageRecord(**fields)


def _service():
    session = AsyncMock()
    service = UsageService(session)
    service.repo = AsyncMock()
    return session, service


def test_identical_retry_is_a_duplicate():
    _, service = _service()
    event = _event()
    service.repo.get_by_request_id.return_value = _record(event)

    result = run(service.ingest(event))

    assert result.duplicate is True
    service.repo.create.assert_not_called()


def test_conflicting_retry_is_rejected():
    _, service = _service()
    service.repo.get_by_request_id.return_value = _record(
        _event(), total_tokens=99, completion_tokens=96
    )

    with pytest.raises(UsageConflictError):
        run(service.ingest(_event()))


def test_ingest_falls_back_to_null_attribution_on_fk_race():
    session, service = _service()
    event = _event(deployment_id=7)
    record = _record(event, deployment_id=None)
    service.repo.get_by_request_id.side_effect = [None, None]
    service.repo.create.side_effect = [
        IntegrityError("INSERT", {}, Exception("fk")),
        record,
    ]

    result = run(service.ingest(event))

    assert result.record.deployment_id is None
    assert service.repo.create.await_count == 2
    session.rollback.assert_awaited_once()


def test_database_failure_propagates():
    _, service = _service()
    service.repo.get_by_request_id.return_value = None
    service.repo.create.side_effect = OperationalError("SELECT", {}, Exception("down"))

    with pytest.raises(OperationalError):
        run(service.ingest(_event()))


def test_inverted_time_range_is_rejected():
    _, service = _service()
    now = datetime.now(UTC)

    with pytest.raises(UsageValidationError):
        run(service.list(UsageFilters(start=now, end=now - timedelta(seconds=1))))
