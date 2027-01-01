"""A turn's beginning and end are named in a recording, and what it asks again is asked once (``turn_steps``,
``chat_store_reader``)."""

from __future__ import annotations

import importlib
import sqlite3
import types
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from agent_runtime.observability import record_work
from agent_runtime.serve.lifecycle import turn_steps
from agent_runtime.vocabulary import function_in, one_reading, read_once


@pytest.fixture
def named():
    loaded = [importlib.import_module(module) for module, *_ in turn_steps._STEPS]
    for _profile in range(2):
        turn_steps.name_a_turns_steps()
    return loaded


def test_each_step_is_named_once_and_does_its_work(named):
    """An upstream release that renames one of them reddens here."""
    for module, (_, name, _step) in zip(named, turn_steps._STEPS):
        function = function_in(module, name)[2]
        assert hasattr(function, turn_steps._HERE) and not hasattr(function.__wrapped__, turn_steps._HERE), name
    from hermes_cli.plugins import PluginManager

    record_work("start", "steps")
    assert PluginManager()._invoke_hook_callback(lambda said, **_: said, {"said": "here"}) == "here"
    assert "plugin hook" in record_work("stop", "steps")["names"]


def test_a_sign_in_is_asked_for_once_in_one_question_and_anew_in_the_next(monkeypatch):
    answers, places = [True, False, True], []

    def reads_its_files():
        for _file in range(3):
            read_once("where they lie", lambda: places.append(1) or True)
        return answers.pop(0)

    asked = turn_steps._once(reads_its_files)
    with one_reading():
        assert asked() and asked()
    # MUTATION: remember it beyond the question and a person who signed out keeps the tool.
    with one_reading():
        assert not asked()
    assert asked() and not answers and len(places) == 3


def _stored(home):
    import persistence_assembly
    from tests.agent_runtime.chat_seed import stored_chat

    home.mkdir()
    with closing(persistence_assembly.open_persistence(persistence_assembly.profile_scope(home=home), eager=True)) as db:
        stored_chat(db, f"chat_of_{home.name}", "neko_supervisor", messages=[("user", "hi")])
    return home


@pytest.fixture
def running(tmp_path, monkeypatch):
    """A home whose chats run here, the store they hold open, and the homes a reader of its own was opened for."""
    import persistence_assembly
    from agent_runtime.store import session_owner

    home, opened, really = _stored(tmp_path / "here"), [], persistence_assembly.open_persistence_reader
    monkeypatch.setattr(persistence_assembly, "open_persistence_reader",
                        lambda home, **how: (opened.append(home), really(home, **how))[1])
    with closing(persistence_assembly.open_persistence(persistence_assembly.profile_scope(home=home), eager=True)) as held:
        authority = types.SimpleNamespace(persistence=held)
        runner = types.SimpleNamespace(session_authorities=types.SimpleNamespace(for_home={home: authority}.get))
        monkeypatch.setattr(session_owner, "_here", types.SimpleNamespace(running=lambda: (runner, None)))
        yield home, held, opened


def _reads(home):
    from agent_runtime.chats import chat_store_reader

    with chat_store_reader(home) as db:
        return db.sessions.get(f"chat_of_{home.name}") is not None


def test_a_running_store_is_read_through(tmp_path, running, monkeypatch):
    """Nothing is opened for a profile whose chats run here; another profile's store is, and a replaced file's."""
    from agent_runtime.chats import chat_store_reader

    home, held, opened = running
    elsewhere = _stored(tmp_path / "elsewhere")
    for _again in range(2):
        assert _reads(home) and not opened
    held.sessions.set_title("chat_of_here", "Written a moment ago")
    with chat_store_reader(home) as db:
        assert db.sessions.get("chat_of_here").title == "Written a moment ago"
        # MUTATION: hand out the chats' own store and a reader writes.
        with pytest.raises(RuntimeError, match="takes no write"):
            db.sessions.set_title("chat_of_here", "By a reader")
    # MUTATION: pass any home's store on and the other agent's chats are looked for in this one's.
    assert _reads(elsewhere) and opened == [elsewhere]
    # MUTATION: leave the question of the file out and a restored store is not read.
    monkeypatch.setattr("agent_runtime.upstream_doors.sessions.session_store_replaced", lambda _store: True)
    assert _reads(home) and opened == [elsewhere, home]


def test_a_read_waits_for_no_writer(running, monkeypatch):
    """Another connection writes, this store's writer is taken, token counts wait to be written and, the second time,
    no read connection is free."""
    from agent_runtime.upstream_doors import session_store_holder

    home, held, opened = running
    assert _reads(home)
    holder, other = session_store_holder(held), sqlite3.connect(home / "state.db", isolation_level=None)
    monkeypatch.setattr(holder, "_token_writer_busy", True)
    other.execute("BEGIN IMMEDIATE")
    with closing(other), ThreadPoolExecutor(1) as person, holder._lock:
        assert person.submit(_reads, home).result(3) and not opened
        taken, holder._thread_read_conn.no_wait = [], True
        while (conn := holder._checkout_read_conn()) is not None:
            taken.append(conn)
        try:
            # MUTATION: read through the store all the same and this waits for the writer.
            assert taken and person.submit(_reads, home).result(3) and opened == [home]
        finally:
            for conn in taken:
                holder._read_pool.put_nowait(conn)
            holder._thread_read_conn.no_wait = holder._token_writer_busy = False
