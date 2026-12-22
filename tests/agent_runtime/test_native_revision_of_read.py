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


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
