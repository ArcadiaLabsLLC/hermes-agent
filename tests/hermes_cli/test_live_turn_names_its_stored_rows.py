"""RT-FU-EVERY-LIVE-CHAT-EVENT-NAMES-THE-STORED-ROW-IT-BECOMES: a live turn names the stored rows a reload draws.

The live frames carried the turn id and element ids, but not the id ``runtime.persona.chat.history`` gives the
turn's stored rows (``curation_state.stored_row_id``: the row's ``message_uid``), so Eternia matched a live reply to
its stored copy by words or time. Once the reply is durable the settle reads the turn's stored rows
(``chat_history_writes.stored_turn_row_ids``) and ``turn.end``, ``chat.final`` and the ``turn_settled`` push
carry ``person_row_id`` and ``reply_row_id``.

Driven through the real handler (``_cmd_mission_chat_message``, the serve's chat turn) with a provider that
writes the native rows the runtime's flush writes; the history read is the function behind
``runtime.persona.chat.history``. Killing mutations: leave ``self.stored_row_ids`` unset in ``_commit_native``,
or drop ``row_ids`` from ``turn.end``, or drop ``reply_row_id`` from ``record_settle``
-> ``test_a_turns_end_frames_name_the_rows_the_history_read_draws`` red.
"""

from __future__ import annotations

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

import json
from types import SimpleNamespace

from agent_runtime.chat_turn import outcome_from_result_lines, record_settle
from agent_runtime.chats import persona_chat_session_messages
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message, chat_turn_root

from tests.hermes_cli.test_mission_chat_budget_payload import (  # type: ignore
    _SESSION_ID,
    _TranscriptDB,
    _seed,
    isolate_agent_runtime_root,
)
from tests.hermes_cli.test_mission_chat_turn_phases import _args  # type: ignore
from tests.chat_turn_request import unserved_turn

__all__ = ["isolate_agent_runtime_root"]

TURN = "rowid_turn"


def _provider(db, *, reply: bool):
    class _Provider:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, *args, **kwargs):
            ready = kwargs.get("agent_ready_callback")
            if ready is not None:
                ready(SimpleNamespace(id="fake-agent"))
            # The rows the runtime's native flush writes for this turn.
            db.messages.append(
                _SESSION_ID, NewMessage(platform_message_id=TURN, role="user", content="please answer")
            )
            if reply:
                db.messages.append(
                    _SESSION_ID,
                    NewMessage(platform_message_id=f"{TURN}:assistant:1", role="assistant", content="hello world"),
                )
            return SimpleNamespace(final_response="hello world" if reply else "", input_tokens=1, output_tokens=2,
                                   total_tokens=3, latency_ms=4, profile_timing={}, raw={})

    return _Provider


def _drive(monkeypatch, capsys, *, reply: bool = True):
    db = _TranscriptDB()
    db.sessions.create(NewSession(session_id=_SESSION_ID, source="agent_runtime_persona_chat"))
    _seed(monkeypatch, _provider(db, reply=reply))
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args(TURN, stream=True))) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    frames = {frame.get("type"): frame for frame in map(json.loads, lines)}
    return db, lines, frames


def test_a_turns_end_frames_name_the_rows_the_history_read_draws(monkeypatch, capsys, isolate_agent_runtime_root):
    db, lines, frames = _drive(monkeypatch, capsys)
    rows = persona_chat_session_messages(session_id=_SESSION_ID, session_db=db)["messages"]
    [person] = [row for row in rows if row["role"] == "operator"]
    [reply] = [row for row in rows if row["role"] == "agent"]
    assert reply["text"] == "hello world"

    for frame in (frames["turn.end"], frames["chat.final"]):
        assert (frame["person_row_id"], frame["reply_row_id"]) == (person["id"], reply["id"])
    settle = record_settle(client_message_id=TURN, session_id=_SESSION_ID, request_id="r1", exit_code=0,
                           outcome=outcome_from_result_lines(lines)).frame()
    assert (settle["person_row_id"], settle["reply_row_id"]) == (person["id"], reply["id"])


def test_a_turn_that_stored_no_reply_names_only_the_person_row(monkeypatch, capsys, isolate_agent_runtime_root):
    db, _, frames = _drive(monkeypatch, capsys, reply=False)
    [person] = [row for row in persona_chat_session_messages(session_id=_SESSION_ID, session_db=db)["messages"]
                if row["role"] == "operator"]
    assert frames["turn.end"]["person_row_id"] == person["id"]
    assert "reply_row_id" not in frames["turn.end"]


STEP_TURN = "rowid_step_turn"


def _stepping_provider(db):
    """A turn that says something, calls a tool, then answers: the rows the core's flush writes, in its order
    (the tool-call row is durable before its tool starts; the reply row before the turn ends)."""

    class _Provider:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, *args, **kwargs):
            say, trace = kwargs["stream_callback"], kwargs["trace_callback"]
            db.messages.append(
                _SESSION_ID, NewMessage(platform_message_id=STEP_TURN, role="user", content="look first")
            )
            say("let me look")
            db.messages.append(_SESSION_ID, NewMessage.from_live(dict(platform_message_id=f'{STEP_TURN}:assistant:1', tool_calls=[{'id': 'call_1', 'type': 'function', 'function': {'name': 'terminal', 'arguments': '{}'}}], role='assistant', content='let me look')))
            trace({"type": "run.tool.started", "tool_name": "terminal", "tool_call_id": "call_1",
                   "summary": "Started tool terminal"})
            db.messages.append(
                _SESSION_ID, NewMessage(tool_call_id="call_1", tool_name="terminal", role="tool", content="ok")
            )
            trace({"type": "run.tool.finished", "tool_name": "terminal", "tool_call_id": "call_1", "status": "passed"})
            say("found it")
            db.messages.append(
                _SESSION_ID,
                NewMessage(platform_message_id=f"{STEP_TURN}:assistant:2", role="assistant", content="found it"),
            )
            return SimpleNamespace(final_response="found it", input_tokens=1, output_tokens=2,
                                   total_tokens=3, latency_ms=4, profile_timing={}, raw={})

    return _Provider


def test_a_said_thing_before_a_tool_names_its_stored_row(monkeypatch, capsys, isolate_agent_runtime_root):
    """Each live segment's ``segment.end`` names the stored row a reload draws for those words: the tool-call
    row for words said before a tool, the reply row for the answer. Killing mutations: drop the
    ``said_row_id`` stamp in ``run._stream_progress`` (first segment red), or drop ``row_id`` from
    ``finish``'s ``end_segment`` (reply segment red)."""

    db = _TranscriptDB()
    db.sessions.create(NewSession(session_id=_SESSION_ID, source="agent_runtime_persona_chat"))
    _seed(monkeypatch, _stepping_provider(db))
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(_args(STEP_TURN, stream=True))) == 0
    frames = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    rows = persona_chat_session_messages(session_id=_SESSION_ID, session_db=db)["messages"]
    stored = {row["text"]: row["id"] for row in rows if row["role"] == "agent"}
    assert set(stored) == {"let me look", "found it"}

    ends = [frame for frame in frames if frame.get("type") == "segment.end"]
    assert [frame.get("row_id") for frame in ends] == [stored["let me look"], stored["found it"]]
