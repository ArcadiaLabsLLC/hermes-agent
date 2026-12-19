"""``retry_of`` through the real chat turn (D2.04 S1 + S3).

A retry names the interrupted turn it re-runs; the turn admits it only when the
target is a reply-less terminal turn (``TERMINAL_TURN_MARKERS``) of the SAME
root, stamps it on its own write-ahead record, and the busy-root queue carries
it to a queued run unchanged. Plan
``docs/agent-runtime-harness/planned/design-sweep-d2-2026-10-10.md`` § D2.04.
"""

from __future__ import annotations

import pytest

from agent_runtime.chat_turn import chat_root_send_queue
from agent_runtime.chat_turn import ChatErrorKind, ExecutionState
from agent_runtime.chat_turn import mission_chat_turn_record
from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.chats import persona_chat_root_lease
from tests._downstream._seams import run_queued_sends_once
from tests.agent_runtime.test_busy_root_send_queue import _count_provider_calls, _door
from tests.agent_runtime.test_chat_lease_finalization_tail import (
    ROOT,
    _args,
    _envelopes,
    _install_chat_lane,
)
from tests.chat_turn_request import unserved_turn

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _seed_target(cmid: str, state: str) -> None:
    persist_mission_chat_turn(
        session_id=ROOT, client_message_id=cmid, turn_id=cmid, elements=[], state=state,
    )


def _retry(handler, cmid: str, retry_of: str, capsys) -> tuple[int, dict]:
    args = _args(cmid)
    args.retry_of = retry_of
    code = handler._cmd_mission_chat_message(unserved_turn(args))
    frames = [f for f in _envelopes(capsys) if f.get("capability_id") == "mission.chat.message"]
    return code, frames[-1]


@pytest.mark.parametrize("target_state", ["interrupted", "budget_exhausted"])
def test_a_retry_of_a_reply_less_terminal_turn_runs_and_records_its_origin(
    monkeypatch, capsys, isolate_agent_runtime_root, target_state
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)
    _seed_target("cm-orig", target_state)

    code, answer = _retry(handler, "cm-retry", "cm-orig", capsys)

    assert code == 0, answer
    assert len(calls) == 1
    record = mission_chat_turn_record(session_id=ROOT, client_message_id="cm-retry")
    assert record["retry_of"] == "cm-orig"
    assert record["state"] == "projected"
    # The original is terminal and is never written again.
    original = mission_chat_turn_record(session_id=ROOT, client_message_id="cm-orig")
    assert original["state"] == target_state and "retried_as" not in original


@pytest.mark.parametrize(
    "seed_state,retry_of",
    [
        (None, "cm-missing"),            # no such turn in this root
        ("projected", "cm-orig"),        # a completed turn: that is regenerate, not retry
        ("executing", "cm-orig"),        # still running: nothing to retry yet
        ("interrupted", "cm-retry"),     # a turn cannot retry itself
    ],
)
def test_a_retry_naming_anything_else_is_refused_before_the_write_ahead(
    monkeypatch, capsys, isolate_agent_runtime_root, seed_state, retry_of
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)
    if seed_state is not None:
        _seed_target("cm-orig", seed_state)

    code, answer = _retry(handler, "cm-retry", retry_of, capsys)

    assert code == 2
    assert answer["execution_state"] == ExecutionState.REJECTED
    assert answer["error_kind"] == ChatErrorKind.CHAT_TURN_RETRY_TARGET_INVALID
    assert answer["retry_of"] == retry_of
    assert calls == []
    assert mission_chat_turn_record(session_id=ROOT, client_message_id="cm-retry") is None


def test_a_retry_queued_behind_a_busy_root_keeps_its_retry_of(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)
    _seed_target("cm-orig", "interrupted")

    with persona_chat_root_lease(ROOT, owner_id="held-by-the-test", observer_kind="cli"):
        code, answer = _retry(handler, "cm-retry", "cm-orig", capsys)
    assert code == 0 and answer["queued"] is True, answer
    entry = chat_root_send_queue.find(ROOT, "cm-retry")
    assert entry is not None and entry.args.get("retry_of") == "cm-orig"

    ran: list[str] = []
    assert run_queued_sends_once(_door(handler, ran))["dispatched"] == 1
    assert len(calls) == 1
    record = mission_chat_turn_record(session_id=ROOT, client_message_id="cm-retry")
    assert record["retry_of"] == "cm-orig"


def test_two_retries_queued_under_one_lease_have_one_successor(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    handler = _install_chat_lane(monkeypatch)
    calls = _count_provider_calls(monkeypatch)
    _seed_target("first", "provider_refused")
    with persona_chat_root_lease(ROOT, owner_id="held", observer_kind="cli"):
        for key in ("one", "two"):
            code, ack = _retry(handler, key, "first", capsys)
            assert code == 0 and ack["queued"]
    ran = []
    for _ in range(2):
        run_queued_sends_once(_door(handler, ran))
    assert ran == ["one", "two"]
    assert len(calls) == 1
    assert mission_chat_turn_record(session_id=ROOT, client_message_id="one")["retry_of"] == "first"
    assert mission_chat_turn_record(session_id=ROOT, client_message_id="two") is None
    code, answer = _retry(handler, "three", "first", capsys)
    assert code == 2 and answer["error_kind"] == ChatErrorKind.CHAT_TURN_RETRY_TARGET_INVALID
    assert len(calls) == 1
