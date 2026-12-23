"""Unit coverage for the persona chat SessionDB persistence path (audit Stage 2A/2B).

These exercise the harness helpers that wire free-floating persona turns into the
shared SessionDB: operator/agent persistence, multi-turn continuity, and the
redaction-on-write boundary. The previous gap was that this orchestration was
exception-wrapped and never directly asserted, so a regression would fail silently.
"""

from tests._downstream.state_db_scope import stored_config

from persistence.conversation.sessions import NewSession

import pytest

from agent_runtime.chat_turn import redact_persona_chat_text
from agent_runtime.chat_binding import ensure_persona_chat_session as _ensure_persona_chat_session
from agent_runtime.chats import persona_chat_session_owner
from agent_runtime.upstream_doors import session_store


@pytest.fixture
def real_store(tmp_path):
    """A real session store: since v0.23.6 the title read and the usage write go through
    upstream's storage interface (``session_store``), which a duck-typed double cannot reach."""
    from tests._downstream.state_db_scope import open_test_store

    db = open_test_store(db_path=tmp_path / "state.db")
    try:
        yield db
    finally:
        db.close()


def _test_chat():
    from tests._downstream.state_db_scope import open_test_store

    db = open_test_store(canonical=False)
    db.sessions.create(NewSession(session_id="s1", source="agent_runtime_persona_chat"))
    return db


def test_ensure_session_returns_true_when_title_already_exists(real_store):
    real_store.sessions.create(NewSession(session_id="s1", source="agent_runtime_persona_chat"))
    real_store.sessions.set_title("s1", "Existing title")

    assert _ensure_persona_chat_session(
        session_db=real_store,
        session_id="s1",
        persona_id="dev",
        title="Replacement title",
        required=True,
    ) is True
    assert session_store(real_store).sessions.get_title("s1") == "Existing title"


def test_ensure_session_persists_exact_owner_metadata_for_future_roots():
    db = _test_chat()
    session_id = "persona_chat_personainst_neko_supervisor_agent_f6f7a51b_012345abcdef"

    assert _ensure_persona_chat_session(
        session_db=db,
        session_id=session_id,
        persona_id="neko_supervisor",
        required=True,
    ) is True

    assert stored_config(db, session_id) == {
        "source": "agent_runtime_persona_chat",
        "persona_id": "neko_supervisor",
        "persona_instance_id": "personainst_neko_supervisor_agent_f6f7a51b",
    }
    assert persona_chat_session_owner(db, session_id) == (
        "personainst_neko_supervisor_agent_f6f7a51b"
    )


def test_legacy_persona_chat_without_duplicate_metadata_keeps_exact_owner():
    db = _test_chat()
    session_id = "persona_chat_personainst_neko_supervisor_agent_f6f7a51b_012345abcdef"
    db.sessions.create(NewSession(session_id=session_id, source="agent_runtime_persona_chat"))

    assert persona_chat_session_owner(db, session_id) == (
        "personainst_neko_supervisor_agent_f6f7a51b"
    )


def test_persona_chat_owner_rejects_non_chat_source_and_conflicting_metadata():
    session_id = "persona_chat_personainst_dev_012345abcdef"
    wrong_source = _test_chat()
    wrong_source.sessions.create(NewSession(session_id=session_id, source="cli"))
    assert persona_chat_session_owner(wrong_source, session_id) is None

    conflicting = _test_chat()
    conflicting.sessions.create(
        NewSession(
            session_id=session_id,
            source="agent_runtime_persona_chat",
            model_config={"source": "agent_runtime_persona_chat", "persona_instance_id": "personainst_qa"},
        )
    )
    assert persona_chat_session_owner(conflicting, session_id) is None


def test_redactor_passes_clean_text():
    assert redact_persona_chat_text("just a normal message") == "just a normal message"
    assert redact_persona_chat_text(None) == ""


def test_chat_body_preserves_code_indentation_and_inline_spacing():
    # Message fidelity: persisted chat bodies must keep code indentation and
    # aligned columns — collapsing intra-line whitespace mangles agent replies.
    body = "def f():\n    return   1\n\ncol_a    col_b"
    assert redact_persona_chat_text(body) == body


def test_chat_body_preserves_the_entire_accepted_body():
    body = "  row\n" * 6000 + "TAIL\n"
    assert redact_persona_chat_text(body) == body
