"""w1-sendprep: a chat turn hashes its native revision from the lineage it already read.

``TurnCommit._build_context`` reads the root's tip and its ancestor-inclusive history once
(timed as ``context_native_history_ms``). It used to compute ``native_revision_before``
through ``persona_chat_native_revision``, which resolves the tip and reads the whole
lineage a second time, untimed, inside ``context_built``. On the Dev persona the first read
is 17–29 ms per warm turn and grows with the transcript; the second cost the same again.

It also hashed ``safe_native_history`` of that lineage a second time, although the fed
history is exactly that list whenever the journal's abandoned filter drops nothing.

*Killing mutations:* restore ``persona_chat_native_revision(session_db, session_id)`` in
``_build_context`` -> lineage reads 1 -> 2, red; drop the ``safe_history=`` hand-off ->
``safe_native_history`` passes 1 -> 2 on the unfiltered case, red.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import conversation_messages
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import ConversationRequest

import types

import pytest

from agent_runtime.chats import (
    native_history_revision,
    native_history_revision_of,
)
from agent_runtime.chats import (
    persona_chat_native_revision,
    persona_chat_native_revision_of_read,
)
from hermes_cli.harness_parts.persona.chat_turn_commit.turn_record import ChatTurnRecord

ROOT = "persona_chat_personainst_dev_agent_root"
TIP = "persona_chat_personainst_dev_agent_root_child"

HISTORY = [
    {"role": "user", "content": "first", "client_message_id": "c1", "platform_message_id": "c1"},
    {"role": "assistant", "content": "reply", "client_message_id": "c1:assistant:0"},
    # a byte-identical duplicate of one logical row, as a compression child folds it
    {"role": "user", "content": "first", "client_message_id": "c1", "platform_message_id": "c1"},
    {"role": "user", "content": "gone", "client_message_id": "c2", "abandoned": True},
    {"role": "user", "content": "second", "client_message_id": "c3", "platform_message_id": "c3"},
    {"role": "tool", "content": "{}", "tool_call_id": "t1"},
]


def _counting_store(history, home):
    from tests._downstream.state_db_scope import open_test_store

    db = open_test_store(home / "state.db")
    db.lineage_reads = db.tip_resolves = 0
    resolve = db.lineage.resolve_resume_target
    resolve(ROOT)

    def count_tip(session_id):
        db.tip_resolves += 1
        return resolve(session_id)

    def read(session_id, request):
        assert session_id == TIP and request.include_lineage
        db.lineage_reads += 1
        return [types.SimpleNamespace(as_openai_message=row.copy) for row in history]

    db.lineage.resolve_resume_target = count_tip
    db.messages.read_conversation = read
    return db


@pytest.fixture
def lineage_home(tmp_path):
    """A store whose ROOT ended in compression and continues in TIP."""
    from contextlib import closing

    from tests._downstream.state_db_scope import open_test_store

    with closing(open_test_store(db_path=tmp_path / "state.db")) as db:
        db.sessions.create(NewSession(session_id=ROOT, source="agent_runtime_persona_chat"))
        db.sessions.end(ROOT, "compression")
        db.sessions.create(NewSession(session_id=TIP, source="agent_runtime_persona_chat", parent_session_id=ROOT))
    return tmp_path


def test_revision_of_a_read_equals_the_fresh_read_revision(lineage_home):
    db = _counting_store(HISTORY, lineage_home)
    fresh = native_history_revision(db, ROOT)
    assert (
        native_history_revision_of(TIP, conversation_messages(db, TIP, ConversationRequest(include_lineage=True)))
        == fresh
    )
    assert native_history_revision_of(TIP, None) == native_history_revision(_counting_store([], lineage_home), ROOT)


def test_session_helper_hashes_the_read_without_reading_again(lineage_home):
    db = _counting_store(HISTORY, lineage_home)
    expected = persona_chat_native_revision(_counting_store(HISTORY, lineage_home), ROOT)
    history = conversation_messages(db, TIP, ConversationRequest(include_lineage=True))
    reads = db.lineage_reads
    assert persona_chat_native_revision_of_read(db, ROOT, TIP, history) == expected
    assert db.lineage_reads == reads and db.tip_resolves == 0


def test_a_store_without_the_native_readers_takes_the_fresh_read_path():
    legacy = types.SimpleNamespace(messages=types.SimpleNamespace(
        read_conversation=lambda sid, request: [types.SimpleNamespace(as_openai_message=row.copy) for row in HISTORY]
    ))
    assert persona_chat_native_revision_of_read(legacy, ROOT, ROOT, list(HISTORY)) == (
        persona_chat_native_revision(legacy, ROOT)
    )


@pytest.mark.parametrize(
    ("journal_abandoned", "fed", "safe_passes"),
    [
        (set(), ["first", "reply", "second"], 1),
        # a journal-abandoned row leaves the fed history but never the revision
        ({"c3"}, ["first", "reply"], 2),
    ],
)
def test_build_context_reads_the_lineage_once_and_keeps_the_revision(
    monkeypatch, journal_abandoned, fed, safe_passes, lineage_home
):
    from agent_runtime.chat_turn import mission_chat_turn_context as turn_context_module
    from agent_runtime.chats.sessions.persona_chat_continuity import wire as wire_module
    from hermes_cli.harness_parts.persona.chat_turn_commit import run as run_module

    monkeypatch.setattr(run_module, "abandoned_mission_chat_message_ids", lambda session_id: journal_abandoned)
    monkeypatch.setattr(run_module, "is_abandoned_mission_chat_message", lambda pid, ids: pid in ids)
    monkeypatch.setattr(run_module, "persona_chat_runtime_registry", lambda: None)
    monkeypatch.setattr(run_module, "_resolve_relay_sender_marker", lambda *a, **k: None)
    monkeypatch.setattr(run_module, "chat_session_model_config", lambda db, sid: {})
    monkeypatch.setattr(run_module, "resolve_mission_chat_turn_seconds", lambda value, **_kw: 240)
    expected = native_history_revision(_counting_store(HISTORY, lineage_home), ROOT)
    passes = []
    real_safe = wire_module.safe_native_history

    def _counting_safe(messages):
        passes.append(len(messages))
        return real_safe(messages)

    monkeypatch.setattr(run_module, "safe_native_history", _counting_safe)
    monkeypatch.setattr(wire_module, "safe_native_history", _counting_safe)
    built = {}

    def _fake_builder(**kwargs):
        built.update(kwargs)
        return types.SimpleNamespace()

    monkeypatch.setattr(turn_context_module, "build_mission_chat_turn_context", _fake_builder)

    marks = []
    db = _counting_store(HISTORY, lineage_home)
    commit = types.SimpleNamespace(
        args=types.SimpleNamespace(),
        session_db=db,
        session_id=ROOT,
        pre_admit_timings={},
        instance_store=None,
        relay_chain_in=None,
        persona=None,
        instance=None,
        cfg=None,
        model_selection={},
        relay_deadline=None,
        turn_relay_chain=(),
        message="hello",
        client_message_id=None,
        redo_of=None,
        turn_record=ChatTurnRecord(),
        turn_phases=types.SimpleNamespace(mark=marks.append, label=lambda name, value: None),
    )

    run_module._RunPhases._build_context(commit)

    assert db.lineage_reads == 1 and db.tip_resolves == 1
    assert len(passes) == safe_passes
    assert commit.native_revision_before == expected
    assert commit.active_session_id == TIP
    assert [row.get("content") for row in built["native_history"]] == fed
    assert "context_native_history_ms" in commit.pre_admit_timings
    assert marks == ["context_built"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
