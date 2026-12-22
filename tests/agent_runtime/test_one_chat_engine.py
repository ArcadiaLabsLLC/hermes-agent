"""With the chats on the session owner, the old engine starts no turn in any chat, whoever sends."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import TurnRequest, run_mission_chat_turn
from agent_runtime.chat_turn.engine import chat_root_send_queue as queue
from agent_runtime.chat_turn.engine.chat_root_send_runner import QueuedSendRunner, RunnerPolicy
from agent_runtime.chat_turn.engine.chat_verb_names import ChatTurnInvalid
from agent_runtime.chat_turn.engine.queue_turn import queue_turn


def test_no_route_starts_an_old_engine_turn_and_none_drops_what_waited(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "store"))
    monkeypatch.delenv("HERMES_SESSION_OWNER_CHATS", raising=False)
    queue.enqueue("root", "waited", {"message": "from before the switch"})
    ran = []
    runner = QueuedSendRunner(policy=RunnerPolicy(run_turn=lambda *turn: ran.append(turn) or (0, {}),
                                                  root_is_idle=lambda _root: True))
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr("agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_message.anchor_turn",
                        lambda _args: pytest.fail("the old engine began a turn"))

    # A person's message, a command line's and a group chat member's: the one door.
    code, payload = run_mission_chat_turn(SimpleNamespace(session_id="root", message="hi"), request=TurnRequest.unserved())
    assert (code, payload["ok"], payload["error_kind"], payload["retry"]) == (2, False, "chat_on_session_owner", "fix_first")
    # A messaging app's, a Work row's and another agent's: the one queue.
    with pytest.raises(ChatTurnInvalid) as refused:
        queue_turn("neko", "personainst_neko", "root", "telegram-1", "hi", requested_by="telegram", origin={})
    assert refused.value.reason == "chat_on_session_owner"

    assert runner.dispatch_once()["dispatched"] == 0
    monkeypatch.delenv("HERMES_SESSION_OWNER_CHATS")
    assert [entry.client_message_id for entry in queue.entries("root")] == ["waited"]
    assert runner.dispatch_once()["dispatched"] == 1
    runner.shutdown(wait=True)
    assert len(ran) == 1
