"""The chats' process remembers the count of each message's tokens however often its chat is read from the store."""

from __future__ import annotations

import json

import pytest

import agent.model_metadata as metadata
import agent.model_metadata_token_memo as memo
from agent_runtime.serve.lifecycle.owner_token_memo import remember_counts_by_contents

PICTURE = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 5000}}


def _exchange(turn: int) -> list[dict]:
    call = {"id": f"call_{turn}", "type": "function", "function": {"name": "look", "arguments": json.dumps({"at": "x" * 90, "n": turn})}}
    return [
        {"role": "user", "content": [{"type": "text", "text": f"see {turn} " + "w" * 200}, PICTURE] if turn % 5 == 0 else f"ask {turn} é漢 " + "q" * 200},
        {"role": "assistant", "content": "", "tool_calls": [call], "reasoning_content": f"think {turn} " + "r" * 300},
        {"role": "tool", "tool_call_id": f"call_{turn}", "content": [{"type": "text", "text": "t" * 400}, PICTURE] if turn % 7 == 0 else f"found {turn} " + "ж" * 400},
        {"role": "assistant", "content": f"answer {turn} " + "a" * 300, "finish_reason": "stop"},
    ]


@pytest.fixture
def by_contents(monkeypatch):
    monkeypatch.setattr(metadata, "_msg_fingerprint", metadata._msg_fingerprint)
    remember_counts_by_contents(metadata)
    metadata._MSG_TOKENS_CACHE.clear()
    yield
    metadata._MSG_TOKENS_CACHE.clear()


def _plain_count(messages: list) -> int:
    from agent.image_token_cost import current_image_token_cost

    return sum(metadata._estimate_message_tokens_without_images(each) + metadata._count_image_tokens(each, current_image_token_cost())
               for each in messages)


def test_a_history_read_again_is_not_counted_again(by_contents, monkeypatch):
    counted, count = [], metadata._estimate_message_tokens_without_images
    monkeypatch.setattr(metadata, "_estimate_message_tokens_without_images", lambda msg: counted.append(1) or count(msg))
    stored = "[]"
    for turn in range(40):
        history = [*json.loads(stored), *_exchange(turn)]  # as the gateway reads it for each message
        told = metadata.estimate_messages_tokens_rough(history)
        stored = json.dumps(history)
    assert len(counted) == len(metadata._MSG_TOKENS_CACHE) == len(history) == 160
    monkeypatch.undo()
    assert told == _plain_count(history)
    assert memo.retained_bytes() == 0


def test_messages_that_differ_are_never_taken_for_each_other(by_contents):
    long = "x" * 100
    for one, other in (({"n": 1}, {"n": True}), ({"n": 1}, {"n": 1.0}), ({"n": 0.0}, {"n": -0.0}), ({"n": [1]}, {"n": (1,)}),
                       ({"a": 1, "b": 2}, {"b": 2, "a": 1}), ({"c": long}, {"c": long + "x"}), ({"c": long + "a"}, {"c": long + "b"}),
                       ({"c": None}, {"c": "None"}), ({"c": ["s", 1]}, {"c": {"s": 1}}), ({"c": []}, {"c": {}}), ({"c": "d"}, {"c": ["d"]})):
        assert metadata._msg_fingerprint(one, []) != metadata._msg_fingerprint(other, []), (one, other)
    with pytest.raises(ValueError):
        metadata._msg_fingerprint({"c": {1, 2}}, [])  # counted without the memo, as before
    odd = [{"role": "user", "content": {1, 2}}, "no message", {"role": "user", "content": None}]
    assert metadata.estimate_messages_tokens_rough(odd) == _plain_count(odd)
