"""Native persistence under a hermetic test home. Each test owns its fixture handles."""

from __future__ import annotations

import os
from types import SimpleNamespace
from contextlib import ExitStack
from pathlib import Path

import pytest

from tests._downstream.id_markers.reasons import STATE_DB_RESOLVES_THROUGH_SCOPE_MARK as _MARK


@pytest.fixture(autouse=True)
def _state_db_resolves_through_scope(request, _hermetic_environment):
    if request.node.get_closest_marker(_MARK) is None:
        return
    from persistence_assembly import profile_scope, store_location

    home = Path(os.environ["HERMES_HOME"]).resolve()
    assert store_location(profile_scope()).resolve().is_relative_to(home)


@pytest.fixture(autouse=True)
def _test_store_lifetime(_hermetic_environment):
    # One test at a time per worker. Also covers stores opened by the test's worker threads.
    global _lifetime
    with ExitStack() as stack:
        _lifetime = stack
        try:
            yield
        finally:
            _lifetime = None


_lifetime: ExitStack | None = None


def open_test_store(db_path=None, *, read_only=False, canonical=True):
    """A real upstream handle, released even when a fixture or assertion fails."""
    from persistence_assembly import open_persistence, open_persistence_reader, profile_scope

    assert _lifetime is not None, "open stores inside the test's hermetic environment"
    path = Path(db_path) if db_path is not None else profile_scope().profile_dir / "state.db"
    assert path.name == "state.db"
    if read_only:
        db = _lifetime.enter_context(open_persistence_reader(path))
        db.ready()
    else:
        db = _lifetime.enter_context(open_persistence(profile_scope(home=path.parent), eager=True))
    if canonical:
        db.__hermes_canonical_session_persistence__ = True
    return db



def session_ids(db):
    from persistence.conversation.sessions import SessionQuery, SessionWindow

    query = SessionQuery(include_children=True, include_archived=True, include_hidden=True,
                         include_subagents=True, project_compression_tips=False)
    return [entry.as_list_row()["id"] for entry in db.sessions.list_sessions(query, SessionWindow(limit=None))]


def all_messages(db):
    return [row.as_wire_row() for sid in session_ids(db) for row in db.messages.read_transcript(sid)]


def stored_config(db, session_id):
    from persistence.conversation.sessions import parse_model_config

    record = db.sessions.get(session_id)
    return parse_model_config(record.model_config) if record else {}


def message_repository(rows):
    """Project a test's synthetic history without constructing a database."""
    def read_transcript(session_id, request):
        return [SimpleNamespace(as_wire_row=row.copy) for row in rows(session_id)]

    def read_conversation(session_id, request):
        return [SimpleNamespace(as_openai_message=row.copy) for row in rows(session_id)]

    return SimpleNamespace(read_transcript=read_transcript, read_conversation=read_conversation)


def session_record(row):
    return None if row is None else SimpleNamespace(as_session_row=row.copy)


def list_entries(rows):
    return [SimpleNamespace(as_list_row=row.copy) for row in rows]


def seed_chat_message(session_id, content, *, role="assistant", model_config=None):
    """One message in a saved chat of the process chat store, the chat created on first use."""
    from persistence.conversation.messages import NewMessage
    from persistence.conversation.sessions import NewSession
    from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE, chat_session_db_path

    db = open_test_store(db_path=chat_session_db_path())
    if db.sessions.get(session_id) is None:
        db.sessions.create(NewSession(session_id=session_id, source=PERSONA_CHAT_SESSION_SOURCE,
                                      model_config=model_config))
    db.messages.append(session_id, NewMessage(role=role, content=content))
    db.close()
