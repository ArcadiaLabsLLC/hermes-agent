"""R011: real temp writers, request ownership and deferred generation transfer.

Each turn holds a native handle on a shared holder generation. A closed handle refuses use.
"""
from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from persistence_assembly import Persistence
from tests._downstream.state_db_scope import open_test_store
from persistence.sqlite import _registry as holders
from agent_runtime.upstream_doors import session_store_holder
from agent_runtime.chats import (
    ChatHeadSource, ChatSessionScope,
)
from agent_runtime.chats import (
    chat_session_writer_owner,
)
from agent_runtime.chats import (
    PersonaChatPersistenceError, default_persona_session_db,
)


def scope_at(path):
    return ChatSessionScope(path, ChatHeadSource.ENV_HEAD_HOME)


def assert_closed(db):
    """The writer's store handle is released (a read through it must fail)."""
    with pytest.raises(RuntimeError, match="after close"):
        db.ready()


def live_writers_at(path):
    """The live physical writer generations for ``path`` (the storage layer's shared holders)."""
    target = path.resolve()
    return [h for h in holders.live_shared_session_dbs() if h.db_path.resolve() == target]


@pytest.fixture
def closes(monkeypatch):
    """Every native writer close, in order."""
    seen = []
    original = Persistence.close
    def counted(self):
        seen.append(self)
        return original(self)
    monkeypatch.setattr(Persistence, "close", counted)
    return seen


@pytest.fixture
def canonical_scope(tmp_path, monkeypatch):
    from agent_runtime.chats import chat_session_scope as scopes
    import hermes_constants
    scope = scope_at(tmp_path / "operator")
    monkeypatch.setattr(scopes, "resolve_process_chat_scope", lambda: scope)
    monkeypatch.setattr(hermes_constants, "get_hermes_home_override", lambda: None)
    return scope


def test_old_overlapping_opens_three_new_turn_owners_one(canonical_scope, monkeypatch):
    """Three overlapping turns: one writer per turn owner (a second acquire in a turn reuses it), and the
    three share ONE physical writer generation, gone once the last turn ends."""
    opens = []
    original = Persistence.__init__
    def counted(self, *args, **kwargs):
        original(self, *args, **kwargs)
        opens.append(self)
    monkeypatch.setattr(Persistence, "__init__", counted)
    barrier = threading.Barrier(3)
    def turn(index):
        with chat_session_writer_owner():
            db = default_persona_session_db()
            assert default_persona_session_db() is db
            barrier.wait(timeout=10)
            db.sessions.create(NewSession(session_id=f"turn-{index}", source="test"))
            holder = session_store_holder(db)
            barrier.wait(timeout=10)
            return db, holder
    with ThreadPoolExecutor(max_workers=3) as pool:
        turns = list(pool.map(turn, range(3)))
    dbs, physical = [db for db, _ in turns], {id(holder) for _, holder in turns}
    assert len(opens) == 3 and len(physical) == 1
    for db in dbs:
        assert_closed(db)
    assert live_writers_at(canonical_scope.db_path) == []
    print("writer census: owned overlapping turns=3; turn writers=3; physical writers=1; final live=0")


def test_sequential_turns_have_no_assumed_serve_owner(canonical_scope):
    with chat_session_writer_owner():
        first = default_persona_session_db()
    assert_closed(first)
    with chat_session_writer_owner():
        second = default_persona_session_db()
    assert second is not first
    assert_closed(second)


def test_two_roots_and_existing_registry_owner_are_independent(tmp_path):
    first_scope, second_scope = scope_at(tmp_path / "one"), scope_at(tmp_path / "two")
    existing = open_test_store(db_path=first_scope.db_path)
    try:
        with chat_session_writer_owner() as owner:
            first, second = owner.acquire(first_scope), owner.acquire(second_scope)
            assert first is not existing and second is not first
            assert session_store_holder(first) is session_store_holder(existing)
            assert session_store_holder(second) is not session_store_holder(first)
            first.sessions.create(NewSession(session_id="one", source="test"))
            second.sessions.create(NewSession(session_id="two", source="test"))
            assert session_record_row(second, "one") is None
        assert_closed(first)
        assert session_record_row(existing, "one") is not None
        assert_closed(second)
    finally:
        existing.close()
    assert_closed(existing)
    assert live_writers_at(first_scope.db_path) == []


@pytest.mark.parametrize("failure", [False, True])
def test_turn_return_or_failure_releases_exactly_once(canonical_scope, closes, failure):
    released = closes
    db = None
    def command():
        nonlocal db
        with chat_session_writer_owner():
            db = default_persona_session_db()
            if failure:
                raise RuntimeError("admission failed")
            return 2
    if failure:
        with pytest.raises(RuntimeError, match="admission failed"):
            command()
    else:
        assert command() == 2
    assert released == [db]
    assert_closed(db)


def test_acquire_failure_publishes_no_lease(canonical_scope, monkeypatch):
    import persistence_assembly
    def fail(*args, **kwargs):
        raise OSError("unavailable")
    monkeypatch.setattr(persistence_assembly, "open_persistence", fail)
    baseline = holders.live_shared_session_dbs()
    with chat_session_writer_owner() as owner:
        with pytest.raises(PersonaChatPersistenceError) as error:
            default_persona_session_db()
        assert error.value.operation == "session_db_acquire"
        assert owner._leases == {}
    assert holders.live_shared_session_dbs() == baseline


def test_unresolved_override_still_refuses_before_registry(canonical_scope, monkeypatch):
    from agent_runtime.chats import chat_session_scope as scopes
    import hermes_constants
    monkeypatch.setattr(scopes, "resolve_process_chat_scope", lambda: ChatSessionScope(canonical_scope.head_home, ChatHeadSource.AMBIENT_HOME))
    monkeypatch.setattr(hermes_constants, "get_hermes_home_override", lambda: canonical_scope.head_home)
    monkeypatch.setattr(Persistence, "__init__", lambda *a, **k: pytest.fail("unauthorized acquire"))
    with chat_session_writer_owner():
        with pytest.raises(PersonaChatPersistenceError):
            default_persona_session_db()


def test_nested_mint_borrows_the_turn_writer_until_owner_exit(canonical_scope, monkeypatch):
    from agent_runtime.chats.sessions import chat_heads
    from agent_runtime.chats.sessions.persona_chat_durability import acquired_persona_session_db
    from agent_runtime.chats import is_canonical_session_persistence

    monkeypatch.setattr(chat_heads, "resolve_conversation_chat_scope", lambda **kw: canonical_scope)
    with chat_session_writer_owner() as owner:
        db = owner.acquire(canonical_scope)
        assert is_canonical_session_persistence(db)
        with acquired_persona_session_db("root") as borrowed:
            assert borrowed is db
        owner.acquire(canonical_scope).ready()
        assert len(live_writers_at(canonical_scope.db_path)) == 1
    assert_closed(db)
    assert not live_writers_at(canonical_scope.db_path)


def test_reader_and_independent_writer_release_the_last_sqlite_reference(canonical_scope):
    from agent_runtime.chats import chat_session_db_read_scope

    with chat_session_writer_owner() as owner:
        writer = owner.acquire(canonical_scope)
        writer.sessions.create(NewSession(session_id="overlap", source="cli"))
        with chat_session_db_read_scope(canonical_scope) as reader:
            assert reader.sessions.get("overlap")
            pin = owner.resident_pin(writer)
            try:
                # A completed read must not retain a transaction blocking this write.
                pin.db.sessions.set_title("overlap", "visible")
                assert reader.sessions.get_title("overlap") == "visible"
            finally:
                pin.close()
        assert len(live_writers_at(canonical_scope.db_path)) == 1
        writer.ready()

    assert not live_writers_at(canonical_scope.db_path)
    assert_closed(reader)
    assert_closed(pin.db)
    assert_closed(writer)
    # On Windows any remaining open SQLite file handle prevents this rename.
    canonical_scope.db_path.rename(canonical_scope.db_path.with_suffix(".released"))
