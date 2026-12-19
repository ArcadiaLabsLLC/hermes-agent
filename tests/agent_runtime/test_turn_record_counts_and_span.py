"""A turn record carries its tool and failure counts and its span (row
``RT-PKG-A-TURN-RECORD-CARRIES-ITS-TOOL-AND-FAILURE-COUNTS-AND-SPAN``): on the record read, on its
``runtime.persona.chat.history`` row and on the live ``turn.end`` frame, all counted the one way.
"""

from __future__ import annotations

import json
from contextlib import closing

from agent_runtime.chat_turn import mission_chat_turn_record, transition_mission_chat_turn
from agent_runtime.chat_turn.engine import chat_frame_emitter
from persistence.conversation.messages import NewMessage
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_chat_history_owner import _call, _chat, _console

TURN = "turn-counted"


def _tool(seq, **fields):
    return {"kind": "tool", "id": f"tool_{seq}", "turn_id": TURN, "seq": seq, "name": "terminal", **fields}


ELEMENTS = [
    {"kind": "segment", "id": "seg_1", "turn_id": TURN, "seq": 1, "text": "Looking."},
    _tool(2, command="pytest -q", outcome="failed"),
    _tool(3, command="sleep 900", outcome="timed_out", timed_out=True),
    _tool(4, command="ls", outcome="passed"),
    _tool(5, outcome="passed"),  # a tool call that ran no command
]
COUNTS = {"tools": 4, "commands": 3, "failures": 1, "timeouts": 1}


def _write(session, state, **extra):
    outcome = transition_mission_chat_turn(session_id=session, client_message_id=TURN, turn_id=TURN, state=state,
                                           elements=ELEMENTS, **extra)
    assert outcome.value == "persisted", outcome
    return mission_chat_turn_record(session_id=session, client_message_id=TURN)


def test_the_record_and_its_history_row_carry_counts_and_span(tmp_path, monkeypatch):
    """Kill-mutations: ``_counted`` counts ``status`` instead of ``outcome`` -> counts red; ``_stamp_endings``
    without the ``before`` check -> the re-settle moves ``ended_at``, red; ``_safe_record`` without the
    terminal check -> the running record answers a stamp, red; ``_carry_turn_activity`` returns at once ->
    the history row has no counts, red."""
    session = _chat(tmp_path, monkeypatch, None)["session_id"]
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(session, NewMessage(role="user", content="run the tests", platform_message_id=TURN))
        db.messages.append(session, NewMessage(role="assistant", content="One failed.", platform_message_id=TURN))

    running = _write(session, "pending", started_at="2026-12-18T01:02:03.000004+00:00")
    assert running["counts"] == COUNTS and running["ended_at"] is None
    assert running["started_at"] == "2026-12-18T01:02:03.000004+00:00"
    _write(session, "executing")
    first = _write(session, "budget_exhausted")
    assert first["ended_at"] == first["updated_at"]
    assert _write(session, "native_committed")["ended_at"] is None  # a proven reply reopens the settled turn
    settled = _write(session, "projected")
    assert settled["ended_at"] == settled["updated_at"] != first["ended_at"]
    assert settled["started_at"] == running["started_at"]
    again = _write(session, "projected", metadata={"projection_event_emitted": True})
    assert again["ended_at"] == settled["ended_at"] != again["updated_at"]

    page = _call("runtime.persona.chat.history", {"session_id": session}, _console())["result"]
    row = next(row for row in page["messages"] if row.get("client_message_id") == TURN and row["role"] == "agent")
    assert (row["turn_counts"], row["turn_started_at"], row["turn_ended_at"]) == (
        COUNTS, settled["started_at"], settled["ended_at"])


def test_the_live_turn_end_frame_counts_as_the_record_does(capsys):
    """Kill-mutation: drop ``counts`` from ``turn.end`` in ``_ChatProtocolV2Emitter.finish`` -> red."""
    emitter = chat_frame_emitter._ChatProtocolV2Emitter(turn_id=TURN, client_message_id=TURN, emit_frames=True)
    emitter.elements.extend(ELEMENTS)
    emitter.finish(state="completed")
    frames = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip().startswith("{")]
    end = next(frame for frame in frames if frame.get("type") == "turn.end")
    assert end["counts"] == COUNTS
