"""RT-FU-EVERY-LIVE-CHAT-EVENT-NAMES-THE-STORED-ROW-IT-BECOMES: a live turn names the stored rows a reload draws.

The live frames carried the turn id and element ids, but not the id ``runtime.persona.chat.history`` gives the
turn's stored rows (``curation.stored_row_id``: the row's ``message_uid``), so Eternia matched a live reply to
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

import json
from types import SimpleNamespace

from agent_runtime.chat_turn_settles import outcome_from_result_lines, record_settle
from agent_runtime.persona_chat_history import persona_chat_session_messages
from hermes_cli.harness_parts.persona import chat_turn_message

from tests.hermes_cli.test_mission_chat_budget_payload import (  # type: ignore
    _SESSION_ID,
    _TranscriptDB,
    _seed,
    isolate_agent_runtime_root,
)
from tests.hermes_cli.test_mission_chat_turn_phases import _args  # type: ignore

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
            db.append_message(_SESSION_ID, "user", "please answer", platform_message_id=TURN)
            if reply:
                db.append_message(_SESSION_ID, "assistant", "hello world", platform_message_id=f"{TURN}:assistant:1")
            return SimpleNamespace(final_response="hello world" if reply else "", input_tokens=1, output_tokens=2,
                                   total_tokens=3, latency_ms=4, profile_timing={}, raw={})

    return _Provider


def _drive(monkeypatch, capsys, *, reply: bool = True):
    db = _TranscriptDB()
    db.create_session(_SESSION_ID, "agent_runtime_persona_chat")
    _seed(monkeypatch, _provider(db, reply=reply))
    monkeypatch.setattr(chat_turn_message, "_default_persona_session_db", lambda: db)
    assert chat_turn_message._cmd_mission_chat_message(_args(TURN, stream=True)) == 0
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
