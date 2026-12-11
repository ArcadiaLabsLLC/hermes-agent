"""A chat's turn trace is read with one call, the frame's ``persona_chat_trace`` row for that agent.

Row RT-PKG-ETERNIA-READS-A-CHATS-TURN-TRACE-WITH-ONE-CALL: Mission Control's trace readers take the trace off
the snapshot frame; ``runtime.persona.chat.trace`` answers the same row from the same builder
(``persona_chat_trace_summary``), so the call and the frame cannot differ.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from hermes_time import now

from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event
from tests.agent_runtime.test_frame_list_reads_boards_chats_channels import (
    DEV, QA, _call, _frame, _result, two_agents_chatting,
)

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _tools(session_id: str, persona_id: str, names: list[str]) -> None:
    log, start = EventLog(), now() - timedelta(minutes=5)
    for offset, name in enumerate(names):
        for kind, step in (("run.tool.started", 0), ("run.tool.finished", 1)):
            log.append(Event(ts=start + timedelta(seconds=offset * 2 + step), type=kind, task_id=None, run_id=None,
                             persona_id=persona_id, payload={"tool_name": name, "summary": f"{name} ran",
                                                             "status": "ok"},
                             session_id=session_id, turn_id="turn-1"))


def test_a_chats_trace_is_the_frames_trace_row(two_agents_chatting):
    """KILLING MUTATION (seen red): the method answering ``{"entries": []}`` instead of the builder's row."""

    _tools("chat_dev_1", "dev", ["read_file", "terminal"])
    frame_rows = {row["persona_instance_id"]: row for row in _frame()["persona_chat_trace"]}

    trace = _result("runtime.persona.chat.trace", {"persona_instance_id": DEV})["trace"]

    assert trace == frame_rows[DEV]
    assert [entry.get("tool_name") for entry in trace["entries"] if entry.get("tool_name")]
    assert trace["session_id"] == "chat_dev_1"


def test_an_agent_with_no_trace_yet_answers_no_entries(two_agents_chatting):
    trace = _result("runtime.persona.chat.trace", {"persona_instance_id": QA})["trace"]

    assert trace == {"persona_instance_id": QA, "persona_id": "qa", "session_id": "chat_qa_1", "entries": []}


@pytest.mark.parametrize("params,code", [({"persona_instance_id": "personainst_nope"}, 4001),
                                         ({}, -32602), ({"persona_instance_id": 7}, -32602),
                                         ({"persona_instance_id": DEV, "limit": 3}, -32602)])
def test_an_unknown_or_bad_id_is_refused(params, code):
    assert _call("runtime.persona.chat.trace", params)["error"]["code"] == code
