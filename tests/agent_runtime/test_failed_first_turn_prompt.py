"""RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-SENDS-THE-AGENTS-FULL-PROMPT-AFTERWARDS.

The mint used to store a one-line placeholder as a chat's system prompt. Upstream reuses a stored
prompt verbatim once a chat has history, so a chat whose first turns failed after their user rows
were stored sent the placeholder, not its agent's prompt, on every turn after. The mint now stores
none, a chat still holding the placeholder is cleared at its next actor open, ownership reads from
``model_config``, and the context record never claims a workspace file the reused prompt lacks.
"""

from __future__ import annotations

from persistence_assembly import Persistence

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.messages import NewMessage

from unittest.mock import MagicMock

from agent.conversation_loop import _restore_or_build_system_prompt
from agent_runtime.chat_binding import ensure_persona_chat_session
from tests._downstream.state_db_scope import open_test_store

BUILT = "BUILT AGENT PROMPT\n\n## app — CLAUDE.md\nrepo rules"
CHAT = "chat_3f2a"  # an id that names no persona: ownership must come from model_config


def _agent(db: Persistence, session_id: str) -> MagicMock:
    """The minimal agent the upstream restore-or-build needs (``tests/agent/test_system_prompt_restore.py``)."""

    agent = MagicMock()
    agent._cached_system_prompt = None
    agent.session_id = session_id
    agent.model, agent.provider, agent.platform = "test-model", "openrouter", "desktop"
    agent._session_db = db
    agent.persistence = db  # AIAgent init's own derivation from a SessionDB
    agent._use_prompt_caching = False
    agent._persist_disabled = False
    agent._build_system_prompt = MagicMock(return_value=BUILT)
    agent.enabled_toolsets = agent.disabled_toolsets = None
    return agent


def _failed_first_turn(db: Persistence, session_id: str) -> list[dict]:
    """The first turn stored its user row, then failed before any prompt persisted."""

    db.messages.append(session_id, NewMessage(role="user", content="hello"))
    return [{"role": "user", "content": "hello"}]


def _mint(db: Persistence, session_id: str = CHAT) -> None:
    assert ensure_persona_chat_session(
        session_db=db, session_id=session_id, persona_id="profile_neko", required=True
    )


def test_a_chat_whose_first_turn_failed_sends_its_agents_prompt_on_its_next_turn(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    _mint(db)
    history = _failed_first_turn(db, CHAT)
    agent = _agent(db, CHAT)

    _restore_or_build_system_prompt(agent, "system message", history)

    # MUTATION: the placeholder back at the mint → the turn replays it (cached == STUB, built never called).
    assert agent._cached_system_prompt == BUILT
    assert session_record_row(db, CHAT)["system_prompt"] == BUILT
