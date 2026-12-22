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
from agent_runtime.chats import ensure_persona_chat_session
from agent_runtime.chats.sessions.persona_chat_history.history_rows import _infer_persona_id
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


def test_a_minted_chat_stores_no_prompt_and_its_owner_still_reads(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    _mint(db)

    row = session_record_row(db, CHAT)

    # MUTATION: the placeholder back at the mint → the stored prompt is that one line.
    assert row["system_prompt"] is None
    assert _infer_persona_id(dict(row), session_id=CHAT) == "profile_neko"


def test_a_chat_whose_first_turn_failed_sends_its_agents_prompt_on_its_next_turn(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    _mint(db)
    history = _failed_first_turn(db, CHAT)
    agent = _agent(db, CHAT)

    _restore_or_build_system_prompt(agent, "system message", history)

    # MUTATION: the placeholder back at the mint → the turn replays it (cached == STUB, built never called).
    assert agent._cached_system_prompt == BUILT
    assert agent._system_prompt_restored_from_session is False
    assert session_record_row(db, CHAT)["system_prompt"] == BUILT


def test_ownership_reads_from_model_config_then_the_id_then_a_legacy_placeholder():
    owned = {"model_config": '{"source": "persona_chat", "persona_id": "profile_neko"}', "system_prompt": BUILT}
    # MUTATION: drop the model_config read → a built-prompt chat whose id names no persona has no owner.
    assert _infer_persona_id(owned, session_id=CHAT) == "profile_neko"
    assert _infer_persona_id({}, session_id="persona_chat_personainst_dev_0123456789ab") is not None
    # A legacy row that carries neither still reads through the old placeholder.
    assert _infer_persona_id({"system_prompt": "Mission Control persona chat for qa"}, session_id=CHAT) == "qa"
    assert _infer_persona_id({"system_prompt": BUILT}, session_id=CHAT) is None
