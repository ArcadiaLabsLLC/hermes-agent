"""A turn's beginning and end are named in a recording, and what it asks again is asked once (``turn_steps``,
``chat_store_reader``)."""

from __future__ import annotations

import importlib
import types
from contextlib import closing

import pytest

from agent_runtime.observability import record_work
from agent_runtime.serve.lifecycle import turn_steps
from agent_runtime.vocabulary import function_in, one_reading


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
    answers = [True, False, True]
    asked = turn_steps._once(lambda: answers.pop(0))
    with one_reading():
        assert asked() and asked()
    # MUTATION: remember it beyond the question and a person who signed out keeps the tool.
    with one_reading():
        assert not asked()
    assert asked() and not answers


def test_a_running_store_is_read_through(tmp_path, monkeypatch):
    """Nothing is opened for a profile whose chats run here; another profile's store is, and a replaced file's."""
    import persistence_assembly
    from agent_runtime.chats import chat_store_reader
    from agent_runtime.store import session_owner
    from tests.agent_runtime.chat_seed import stored_chat

    homes = [tmp_path / name for name in ("here", "elsewhere")]
    for home in homes:
        home.mkdir()
        with closing(persistence_assembly.open_persistence(persistence_assembly.profile_scope(home=home), eager=True)) as db:
            stored_chat(db, f"chat_of_{home.name}", "neko_supervisor", messages=[("user", "hi")])
    opened, really = [], persistence_assembly.open_persistence_reader
    monkeypatch.setattr(persistence_assembly, "open_persistence_reader", lambda home, **how: (opened.append(home), really(home, **how))[1])
    with closing(persistence_assembly.open_persistence(persistence_assembly.profile_scope(home=homes[0]), eager=True)) as held:
        authority = types.SimpleNamespace(persistence=held)
        runner = types.SimpleNamespace(session_authorities=types.SimpleNamespace(for_home={homes[0]: authority}.get))
        monkeypatch.setattr(session_owner, "_here", types.SimpleNamespace(running=lambda: (runner, None)))

        def reads(home):
            with chat_store_reader(home) as db:
                found = db.sessions.get(f"chat_of_{home.name}")
                db.close()
            return found is not None

        for _again in range(2):  # the reader that was closed is not the chats' own
            assert reads(homes[0]) and not opened
        held.sessions.set_title("chat_of_here", "Written a moment ago")
        with chat_store_reader(homes[0]) as db:
            assert db.sessions.get("chat_of_here").title == "Written a moment ago"
        # MUTATION: pass any home's store on and the other agent's chats are looked for in this one's.
        assert reads(homes[1]) and opened == [homes[1]]
        # MUTATION: leave the question of the file out and a restored store is not read.
        monkeypatch.setattr("agent_runtime.upstream_doors.sessions.session_store_replaced", lambda _store: True)
        assert reads(homes[0]) and opened == homes[::-1]
