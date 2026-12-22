"""Incremental SSE usage extraction.

The relay forwards upstream bytes unchanged except for an internally requested
usage-only chunk, which is withheld from clients that never asked for it. The
parser is byte-buffered, so events split across network chunks, several events
in one chunk, and UTF-8 sequences split across chunks all behave correctly.
"""

import json
from dataclasses import dataclass

DONE = "[DONE]"


@dataclass(frozen=True)
class StreamUsage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


def _valid_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def parse_usage(payload) -> StreamUsage | None:
    """Return authoritative token counts, or None when absent/malformed."""
    if not isinstance(payload, dict):
        return None
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    total = usage.get("total_tokens")
    if not (_valid_count(prompt) and _valid_count(completion) and _valid_count(total)):
        return None
    if total != prompt + completion:
        return None
    return StreamUsage(prompt, completion, total)


def _event_separator(buffer: bytes) -> tuple[int, int] | None:
    lf = buffer.find(b"\n\n")
    crlf = buffer.find(b"\r\n\r\n")
    candidates = []
    if lf >= 0:
        candidates.append((lf, 2))
    if crlf >= 0:
        candidates.append((crlf, 4))
    return min(candidates) if candidates else None


def _has_content(payload: dict) -> bool:
    choices = payload.get("choices")
    if not isinstance(choices, list):
        return False
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        delta = choice.get("delta")
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str) and content:
                return True
    return False


def _data_payload(event: bytes) -> str | None:
    text = event.decode("utf-8", "replace")
    lines = text.replace("\r\n", "\n").split("\n")
    data = []
    for line in lines:
        if line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    return "\n".join(data).strip() if data else None


class SseUsageExtractor:
    def __init__(self, drop_internal_usage: bool, public_model: str | None = None):
        self.buffer = b""
        self.drop_internal_usage = drop_internal_usage
        self.public_model = public_model
        self.usage: StreamUsage | None = None
        self.saw_done = False
        self.first_content_seen = False

    def feed(self, chunk: bytes) -> list[bytes]:
        """Consume a network chunk; return the events to forward, in order."""
        self.buffer += chunk
        forwarded: list[bytes] = []
        while True:
            found = _event_separator(self.buffer)
            if found is None:
                break
            index, length = found
            event = self.buffer[: index + length]
            self.buffer = self.buffer[index + length :]
            drop, event = self._inspect(event)
            if not drop:
                forwarded.append(event)
        return forwarded

    def flush(self) -> bytes:
        """Return any trailing bytes that never formed a complete event."""
        trailing, self.buffer = self.buffer, b""
        return trailing

    def _inspect(self, event: bytes) -> tuple[bool, bytes]:
        """Record usage; return (drop, event), rewriting the public model name."""
        data = _data_payload(event)
        if data is None:
            return False, event
        if data == DONE:
            self.saw_done = True
            return False, event
        try:
            payload = json.loads(data)
        except ValueError:
            return False, event
        if not isinstance(payload, dict):
            return False, event
        if self.public_model and payload.get("model") != self.public_model:
            payload["model"] = self.public_model
            event = (
                b"data: "
                + json.dumps(payload, separators=(",", ":")).encode()
                + b"\n\n"
            )
        if not self.first_content_seen and _has_content(payload):
            self.first_content_seen = True
        if "usage" not in payload:
            return False, event

        parsed = parse_usage(payload)
        if parsed is not None:
            self.usage = parsed
        usage_only = not payload.get("choices")
        return (usage_only and self.drop_internal_usage), event
