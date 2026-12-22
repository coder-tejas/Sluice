import json

from sluice_router.sse import SseUsageExtractor, parse_usage


def _event(payload: dict) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


def test_parse_usage_accepts_openai_shape():
    usage = parse_usage(
        {"usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}}
    )
    assert usage.prompt_tokens == 3
    assert usage.completion_tokens == 2
    assert usage.total_tokens == 5


def test_parse_usage_rejects_malformed_values():
    assert parse_usage({"usage": {"prompt_tokens": "3"}}) is None
    assert parse_usage({"usage": {"prompt_tokens": 3, "completion_tokens": 2}}) is None
    assert (
        parse_usage(
            {"usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 9}}
        )
        is None
    )
    assert parse_usage({"usage": None}) is None
    assert parse_usage({}) is None


def test_event_split_across_chunks():
    extractor = SseUsageExtractor(drop_internal_usage=True)
    first = _event({"choices": [{"delta": {"content": "hi"}}]})
    second = _event(
        {
            "choices": [],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }
    )

    out = extractor.feed(first[:10])
    out += extractor.feed(first[10:] + second[:7])
    out += extractor.feed(second[7:])

    assert out == [first]
    assert extractor.usage.total_tokens == 3


def test_multiple_events_in_one_chunk():
    extractor = SseUsageExtractor(drop_internal_usage=False)
    one = _event({"choices": [{"delta": {"content": "a"}}]})
    two = _event({"choices": [{"delta": {"content": "b"}}]})

    out = extractor.feed(one + two)

    assert out == [one, two]


def test_utf8_split_across_chunks_is_forwarded_intact():
    extractor = SseUsageExtractor(drop_internal_usage=True)
    event = _event({"choices": [{"delta": {"content": "héllo ✓"}}]})
    marker = "é".encode()
    cut = event.index(marker) + 1

    out = extractor.feed(event[:cut]) + extractor.feed(event[cut:])

    assert b"".join(out) == event


def test_usage_only_event_is_dropped_when_internal():
    extractor = SseUsageExtractor(drop_internal_usage=True)
    usage_event = _event(
        {
            "choices": [],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }
    )

    assert extractor.feed(usage_event) == []
    assert extractor.usage.total_tokens == 3


def test_usage_event_is_forwarded_when_client_requested_it():
    extractor = SseUsageExtractor(drop_internal_usage=False)
    usage_event = _event(
        {
            "choices": [],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }
    )

    assert extractor.feed(usage_event) == [usage_event]


def test_done_marker_is_detected():
    extractor = SseUsageExtractor(drop_internal_usage=True)

    assert extractor.feed(b"data: [DONE]\n\n") == [b"data: [DONE]\n\n"]
    assert extractor.saw_done is True


def test_crlf_separated_events():
    extractor = SseUsageExtractor(drop_internal_usage=True)
    event = b'data: {"choices":[{"delta":{"content":"x"}}]}\r\n\r\n'

    assert extractor.feed(event) == [event]


def test_partial_trailing_event_is_flushed_unchanged():
    extractor = SseUsageExtractor(drop_internal_usage=True)
    partial = b'data: {"choices":[{"delta":{"content":"x"}}]}'

    extractor.feed(partial)

    assert extractor.flush() == partial


def test_malformed_json_event_is_forwarded():
    extractor = SseUsageExtractor(drop_internal_usage=True)
    event = b"data: {not json\n\n"

    assert extractor.feed(event) == [event]
    assert extractor.usage is None


def test_first_content_ignores_role_and_empty_deltas():
    extractor = SseUsageExtractor(drop_internal_usage=True)

    extractor.feed(_event({"choices": [{"delta": {"role": "assistant"}}]}))
    extractor.feed(_event({"choices": [{"delta": {"content": ""}}]}))
    extractor.feed(_event({"choices": [{"delta": {}, "finish_reason": None}]}))
    assert extractor.first_content_seen is False

    extractor.feed(_event({"choices": [{"delta": {"content": "x"}}]}))
    assert extractor.first_content_seen is True


def test_first_content_ignores_usage_only_event():
    extractor = SseUsageExtractor(drop_internal_usage=True)

    extractor.feed(
        _event(
            {
                "choices": [],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 2,
                    "total_tokens": 3,
                },
            }
        )
    )

    assert extractor.first_content_seen is False
