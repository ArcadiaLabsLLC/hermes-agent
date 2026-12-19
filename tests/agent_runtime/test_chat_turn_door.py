"""The chat-turn door, read as its consumers read it (RT-PKG-THE-CHAT-TURN-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Killing mutations (recorded in the landing commit):
- a private name back on the door (``"_turn_workspace": ...`` in ``_LAZY_EXPORTS``) -> the surface test reds;
- a door entry pointing at a module that does not hold the name -> the surface test reds;
- ``_perform_chat_turn`` without its replay arm -> the once-only test reds;
- ``perform_chat_turn`` without its unknown-verb guard -> the unknown-verb test reds.
"""

from __future__ import annotations

import pytest

import agent_runtime.chat_turn as door
from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD, REFUSED_INVALID
from agent_runtime.serve.rpc.serve_rpc.chat_send_params import perform_chat_turn_from_params


def test_the_door_serves_every_name_it_lists_and_no_private_one():
    assert not [name for name in door.__all__ if name.startswith("_")]
    assert [name for name in door.__all__ if not hasattr(door, name)] == []


def _params() -> dict:
    return {"turn_request_id": "turn-door-1", "persona_id": "dev", "message": "hello"}


def test_a_message_through_the_door_runs_once_and_its_retry_is_a_replay():
    spawned: list[str] = []

    def spawn(request_id, argv, turn_request_id):
        spawned.append(turn_request_id)

    first = perform_chat_turn_from_params(_params(), verb=CHAT_MESSAGE_METHOD, spawn=spawn)
    retry = perform_chat_turn_from_params(_params(), verb=CHAT_MESSAGE_METHOD, spawn=spawn)

    assert first.refusal is None and first.result["accepted"] is True
    assert first.result["idempotent_replay"] is False
    assert retry.refusal is None and retry.result["idempotent_replay"] is True
    assert retry.result["request_id"] == first.result["request_id"]
    assert spawned == ["turn-door-1"], "the retry must not start a second turn"


def test_an_unknown_verb_is_refused_as_invalid_and_starts_nothing():
    outcome = perform_chat_turn_from_params(_params(), verb="runtime.chat.unknown",
                                spawn=lambda *_args: pytest.fail("an unknown verb must not spawn"))

    assert outcome.result is None
    assert outcome.refusal.kind == REFUSED_INVALID
    assert outcome.refusal.data == {"reason": "unknown_chat_verb", "retry": "fix_first", "retryable": False}
