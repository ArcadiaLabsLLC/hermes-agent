"""A message sent to steer a running reply is not lost when that reply fails.

RT-STEER-LOST-WHEN-TURN-FAILS. The steer watcher acknowledges a steer ACCEPTED once the
agent's ``steer()`` took it, and the agent holds it only in memory. A run that returns hands
the undrained part back (``pending_steer``, ``test_leftover_steer_next_turn``); a run that
raises, or that the hard wall ends, hands back nothing, and the operator's accepted message
was gone. The watcher now keeps an on-disk ledger of what it accepted and the turn's settle
re-delivers what never reached the transcript as the root's next turn.

The handler, lease, journal, steer watcher and send queue are the production ones; only the
provider is stubbed, and it steers itself mid-run through the real submit door.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import chat_root_send_queue
from agent_runtime.store import send_queue_has_entries
from agent_runtime.install_roots import roots
from agent_runtime.chat_turn import start_active_mission_chat_turn, submit_mission_chat_steer, take_accepted_steers
from agent_runtime.chat_turn.engine.turn_pipeline import chat_history_writes
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
from tests.agent_runtime.test_chat_lease_finalization_tail import ROOT, _args, _install_chat_lane
from tests.chat_turn_request import unserved_turn

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


class _Agent:
    def steer(self, text) -> bool:
        return True


def _steer(turn_id: str, steer_id: str, text: str, *, notification: bool = False) -> None:
    """One steer through the real door, accepted by a live watcher bound to ``turn_id``."""

    handle = start_active_mission_chat_turn(
        runtime_root=roots.store_root(), session_id=ROOT, agent=_Agent(), client_message_id=turn_id)
    try:
        ack = submit_mission_chat_steer(
            runtime_root=roots.store_root(), session_id=ROOT, message=text,
            client_message_id=steer_id, notification=notification)
    finally:
        handle.close()
    assert ack["ok"] is True and ack["execution_state"] == "accepted"


def _provider(monkeypatch, *, steers: dict[str, list[tuple]], fails: set[str]) -> None:
    class _Provider:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, **kwargs):
            turn_id = kwargs["client_message_id"]
            for steer in steers.get(turn_id, []):
                _steer(turn_id, *steer)
            if turn_id in fails:
                raise RuntimeError("the provider connection died")
            return SimpleNamespace(final_response="reply", input_tokens=1, output_tokens=2, total_tokens=3, raw={})

    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _Provider)


def test_a_steer_accepted_by_a_turn_that_fails_becomes_the_next_turn(monkeypatch, isolate_agent_runtime_root):
    handler = _install_chat_lane(monkeypatch)
    _provider(monkeypatch, steers={"cm-fails": [("cm-steer-1", "also check the logs")]}, fails={"cm-fails"})

    assert handler._cmd_mission_chat_message(unserved_turn(_args("cm-fails"))) != 0

    entry = chat_root_send_queue.find(ROOT, "steer-next-cm-steer-1")
    assert entry is not None, "the accepted steer was lost with the failed turn"
    assert entry.args["message"] == "also check the logs"
    assert entry.args["session_id"] == ROOT and entry.args["new_session"] is False
    assert take_accepted_steers(runtime_root=roots.store_root(), session_id=ROOT) == []


def test_a_steer_the_transcript_already_holds_is_not_sent_twice(monkeypatch, isolate_agent_runtime_root):
    handler = _install_chat_lane(monkeypatch)
    _provider(monkeypatch, steers={"cm-fails": [("cm-steer-1", "also check the logs")]}, fails={"cm-fails"})
    monkeypatch.setattr(
        chat_history_writes, "_persona_chat_existing_turn",
        lambda **kwargs: {"operator": {"role": "user"}} if kwargs["client_message_id"] == "cm-steer-1" else {},
    )

    assert handler._cmd_mission_chat_message(unserved_turn(_args("cm-fails"))) != 0
    assert chat_root_send_queue.find(ROOT, "steer-next-cm-steer-1") is None


def test_a_turn_that_returns_does_not_resend_a_steer_it_absorbed(monkeypatch, isolate_agent_runtime_root):
    """The twin: the run returned and the steer's row is in the transcript; it is not re-sent.
    (A returned turn's steer that is in neither the transcript nor ``pending_steer`` IS
    re-delivered: ``test_steer_accepted_as_reply_ends``.)"""

    handler = _install_chat_lane(monkeypatch)
    _provider(monkeypatch, steers={"cm-fine": [("cm-steer-1", "also check the logs")]}, fails=set())
    monkeypatch.setattr(
        chat_history_writes, "_persona_chat_existing_turn",
        lambda **kwargs: {"operator": {"role": "user"}} if kwargs["client_message_id"] == "cm-steer-1" else {},
    )

    assert handler._cmd_mission_chat_message(unserved_turn(_args("cm-fine"))) == 0
    assert not send_queue_has_entries(ROOT)
    assert take_accepted_steers(runtime_root=roots.store_root(), session_id=ROOT) == []


def test_a_dead_turns_steer_is_delivered_after_the_next_turn(monkeypatch, isolate_agent_runtime_root):
    """An executor that died left its ledger behind; the root's next settle re-delivers it."""

    handler = _install_chat_lane(monkeypatch)
    _provider(monkeypatch, steers={}, fails=set())
    _steer("cm-dead", "cm-steer-orphan", "this was typed before the crash")
    _steer("cm-dead", "cm-notice", "process 12 exited", notification=True)

    assert handler._cmd_mission_chat_message(unserved_turn(_args("cm-after"))) == 0
    entry = chat_root_send_queue.find(ROOT, "steer-next-cm-steer-orphan")
    assert entry is not None and entry.args["message"] == "this was typed before the crash"
    assert chat_root_send_queue.find(ROOT, "steer-next-cm-notice") is None, "a process notice was sent as operator input"
