"""Every chat ``SessionDB`` acquisition declares READ or WRITE, and a READ never creates the store.

Runtime-queue row (lane W3-D follow-up): the read door created an ABSENT store
with a writer open, because ``None`` there would have dropped bound sessions
unaccounted. Now a READ answers ``None`` for an absent store, and the history
projection accounts each bound session in it as ``session_db_absent``.
"""

from __future__ import annotations
from agent_runtime.chats import bind_chat

import pytest

from agent_runtime.chats import chat_session_scope
from agent_runtime.chats.sessions import chat_session_db
from agent_runtime.chats import (
    SESSION_DB_ABSENT,
    ChatHeadSource,
    ChatSessionScope,
    SessionDbAccess,
    open_chat_session_db,
)
from agent_runtime.chats import persona_chat_history_summary
from agent_runtime.vocabulary import ProjectionAccountant


@pytest.fixture
def scope(tmp_path, monkeypatch):
    home = tmp_path / "head"
    home.mkdir()
    resolved = ChatSessionScope(head_home=home, source=ChatHeadSource.ENV_HEAD_HOME)
    monkeypatch.setattr(chat_session_scope, "resolve_process_chat_scope", lambda: resolved)
    return resolved


def test_the_access_is_declared_or_the_call_is_refused(scope):
    with pytest.raises(TypeError):
        open_chat_session_db(scope)  # type: ignore[call-arg]


def test_a_read_of_an_absent_store_creates_nothing_and_a_write_creates_it(scope):
    """*Killing mutation:* drop the ``read and not _store_exists`` early return."""

    with chat_session_db.chat_session_db_read_scope(scope) as reader:
        assert reader is None
    assert not scope.db_path.exists(), "a READ created the store"
    # Positive control: the same door, WRITE, does create it — and a READ now attaches.
    writer = open_chat_session_db(scope, access=SessionDbAccess.WRITE)
    assert writer is not None and scope.db_path.is_file()
    writer.close()
    with chat_session_db.chat_session_db_read_scope(scope) as reader:
        assert reader is not None and reader.read_only
    with pytest.raises(RuntimeError, match="after close"):
        reader.ready()


def test_a_bound_session_in_an_absent_store_is_a_typed_drop(scope, isolate_agent_runtime_root):
    """*Killing mutation:* drop ``summary.account_absent_store()`` — the bound
    session vanishes from the projection with no reason recorded."""

    from agent_runtime.agents import PersonaInstanceStore

    bound = bind_chat(PersonaInstanceStore(), persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_bound")
    accountant = ProjectionAccountant("persona_chat_history")

    rows = persona_chat_history_summary(persona_instances=[bound], accountant=accountant)

    assert rows == []
    assert not scope.db_path.exists(), "the projection's read created the store"
    summary = accountant.summary()
    assert summary["reasons"] == {SESSION_DB_ABSENT: 1}, summary
    assert SESSION_DB_ABSENT not in summary["by_design"]


def test_a_present_store_missing_the_row_is_still_session_not_in_db(scope, isolate_agent_runtime_root):
    """Positive control: the absent-store drop is not the only drop the capture sees."""

    from agent_runtime.agents import PersonaInstanceStore

    open_chat_session_db(scope, access=SessionDbAccess.WRITE).close()
    bound = bind_chat(PersonaInstanceStore(), persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_bound")
    accountant = ProjectionAccountant("persona_chat_history")

    persona_chat_history_summary(persona_instances=[bound], accountant=accountant)

    assert accountant.summary()["reasons"] == {"session_not_in_db": 1}


def test_a_store_file_with_no_sessions_table_reads_as_absent(scope, isolate_agent_runtime_root):
    """RT-CONVERSATION-LIST-FRESH-STORE-NO-SESSIONS-TABLE: a writer creates the file
    before its schema; a read landing between the two answers like an absent store.

    *Killing mutation:* ``_store_exists`` back to ``Path(db_path).is_file()`` — the
    READ attaches the bare file and the summary accounts nothing (or a caller hits
    "no such table: sessions").
    """

    from agent_runtime.agents import PersonaInstanceStore

    scope.db_path.touch()  # what a writer leaves before its schema
    with chat_session_db.chat_session_db_read_scope(scope) as reader:
        assert reader is None
    assert not chat_session_db.chat_session_store_exists(scope)
    bound = bind_chat(PersonaInstanceStore(), persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_bound")
    accountant = ProjectionAccountant("persona_chat_history")

    assert persona_chat_history_summary(persona_instances=[bound], accountant=accountant) == []
    assert accountant.summary()["reasons"] == {SESSION_DB_ABSENT: 1}
    # Positive control: once a writer gives it the schema, it is a store again.
    open_chat_session_db(scope, access=SessionDbAccess.WRITE).close()
    assert chat_session_db.chat_session_store_exists(scope)


def test_a_failed_attach_and_a_failed_consumer_release_their_readers(scope, monkeypatch):
    import persistence_assembly
    from persistence_assembly import Persistence

    # Keep the generators alive. Refcount-driven finalization would hide a missed close.
    attached = []
    open_reader = persistence_assembly.open_persistence_reader

    def retained_reader(path):
        attached.append(open_reader(path))
        return attached[-1]

    monkeypatch.setattr(persistence_assembly, "open_persistence_reader", retained_reader)

    open_chat_session_db(scope, access=SessionDbAccess.WRITE).close()
    with pytest.raises(ValueError, match="consumer"):
        with chat_session_db.chat_session_db_read_scope(scope) as reader:
            reader.ready()
            raise ValueError("consumer")
    with pytest.raises(RuntimeError, match="after close"):
        reader.ready()

    attempted = []

    def fail_after_attach(db):
        attempted.append(db)
        db.sessions.get("probe")
        raise OSError("attach")

    with monkeypatch.context() as patch:
        patch.setattr(Persistence, "ready", fail_after_attach, raising=False)
        with chat_session_db.chat_session_db_read_scope(scope) as reader:
            assert reader is None
    failed, = attempted
    with pytest.raises(RuntimeError, match="after close"):
        failed.ready()


def test_the_operator_agent_borrows_the_exact_writer(scope, monkeypatch):
    from types import SimpleNamespace

    import run_agent
    from agent_runtime.chat_turn.engine.operator_agent_build import build_agent

    monkeypatch.setattr(run_agent, "AIAgent", SimpleNamespace)
    with open_chat_session_db(scope, access=SessionDbAccess.WRITE) as writer:
        agent = build_agent(session_db=writer)
        assert agent.persistence is writer
        assert not hasattr(agent, "session_db")
        writer.ready()
        with chat_session_db.chat_session_db_read_scope(scope) as reader:
            with pytest.raises(ValueError, match="writable"):
                build_agent(session_db=reader)
