"""A turn record carries its tool and failure counts and its span (row
``RT-PKG-A-TURN-RECORD-CARRIES-ITS-TOOL-AND-FAILURE-COUNTS-AND-SPAN``): on the record read, on its
``runtime.persona.chat.history`` row and on the live ``turn.end`` frame, all counted the one way.
"""

from __future__ import annotations

import json

from agent_runtime.chat_turn.engine import chat_frame_emitter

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


def test_the_live_turn_end_frame_counts_as_the_record_does(capsys):
    """Kill-mutation: drop ``counts`` from ``turn.end`` in ``ChatProtocolV2Emitter.finish`` -> red."""
    emitter = chat_frame_emitter.ChatProtocolV2Emitter(turn_id=TURN, client_message_id=TURN, emit_frames=True)
    emitter.elements.extend(ELEMENTS)
    emitter.finish(state="completed")
    frames = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip().startswith("{")]
    end = next(frame for frame in frames if frame.get("type") == "turn.end")
    assert end["counts"] == COUNTS
