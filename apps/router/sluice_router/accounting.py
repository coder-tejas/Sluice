"""Bounded asynchronous delivery of usage events to the control plane.

The router's inference path must never wait on PostgreSQL. Events are queued
in a bounded in-memory queue and delivered by one background worker with
bounded retries. Delivery is at-most-once: events still in memory are lost if
the process crashes, and drops are logged rather than hidden.
"""

import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime

import httpx
import structlog

logger = structlog.get_logger("sluice_router.accounting")


@dataclass(frozen=True)
class UsageEvent:
    request_id: str
    requested_model: str
    streaming: bool
    outcome: str
    status_code: int | None
    started_at: datetime
    completed_at: datetime
    duration_ms: int
    usage_status: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    api_key_id: int | None = None
    model_version_id: int | None = None
    deployment_id: int | None = None

    def payload(self) -> dict:
        data = asdict(self)
        data["started_at"] = self.started_at.isoformat()
        data["completed_at"] = self.completed_at.isoformat()
        return data


class AccountingSink:
    async def start(self) -> None:
        return None

    async def record(self, event: UsageEvent) -> None:
        raise NotImplementedError

    async def aclose(self) -> None:
        return None


class NullAccountingSink(AccountingSink):
    """Used when no internal token is configured; delivery is disabled.

    The router logs a single startup warning in that case instead of one line
    per request.
    """

    async def record(self, event: UsageEvent) -> None:
        return None


class HttpAccountingSink(AccountingSink):
    def __init__(
        self,
        base_url: str,
        token: str,
        queue_size: int = 1000,
        max_attempts: int = 3,
        shutdown_timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.token = token
        self.max_attempts = max_attempts
        self.shutdown_timeout = shutdown_timeout
        self.queue: asyncio.Queue[UsageEvent] = asyncio.Queue(maxsize=queue_size)
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(5.0, connect=2.0),
            transport=transport,
        )
        self.worker: asyncio.Task | None = None
        self.counters = {
            "received": 0,
            "persisted": 0,
            "duplicates": 0,
            "conflicts": 0,
            "rejected": 0,
            "retries": 0,
            "dropped": 0,
        }

    async def start(self) -> None:
        if self.worker is None:
            self.worker = asyncio.create_task(self._run(), name="usage-delivery")

    async def record(self, event: UsageEvent) -> None:
        self.counters["received"] += 1
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.counters["dropped"] += 1
            logger.warning(
                "usage_event_dropped",
                reason="queue_full",
                request_id=event.request_id,
                dropped=self.counters["dropped"],
            )

    async def _run(self) -> None:
        while True:
            event = await self.queue.get()
            try:
                await self._deliver(event)
            finally:
                self.queue.task_done()

    async def _deliver(self, event: UsageEvent) -> None:
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = await self.client.post(
                    "/v1/usage/events",
                    json=event.payload(),
                    headers={"X-Internal-Token": self.token},
                )
            except httpx.HTTPError as exc:
                reason = type(exc).__name__
            else:
                if response.status_code in (200, 201):
                    if response.json().get("duplicate"):
                        self.counters["duplicates"] += 1
                    else:
                        self.counters["persisted"] += 1
                    return
                if response.status_code == 409:
                    self.counters["conflicts"] += 1
                    logger.warning("usage_event_conflict", request_id=event.request_id)
                    return
                if response.status_code < 500:
                    self.counters["rejected"] += 1
                    logger.error(
                        "usage_event_rejected",
                        request_id=event.request_id,
                        status_code=response.status_code,
                    )
                    return
                reason = f"HTTP {response.status_code}"

            if attempt < self.max_attempts:
                self.counters["retries"] += 1
                await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
            else:
                self.counters["dropped"] += 1
                logger.error(
                    "usage_event_delivery_failed",
                    request_id=event.request_id,
                    attempts=attempt,
                    reason=reason,
                    dropped=self.counters["dropped"],
                )

    async def aclose(self) -> None:
        if self.worker is not None:
            try:
                await asyncio.wait_for(self.queue.join(), timeout=self.shutdown_timeout)
            except TimeoutError:
                logger.warning(
                    "usage_delivery_shutdown_timeout",
                    remaining=self.queue.qsize(),
                )
            self.worker.cancel()
            try:
                await self.worker
            except asyncio.CancelledError:
                pass
            self.worker = None
        await self.client.aclose()
