"""One agent in the roster and placed in a workspace (``qa_persona``, ``placed_agent``), two accounts, and the head home
its chats are kept under (``chat_head``, in force for every test of a file that imports it)."""

from __future__ import annotations

import pytest

from agent_runtime.serve_methods import serve_rpc
from tests.agent_runtime.office_seed import seed_workspace_record

WORKSPACE = "ws_open_chat_test"
PERSONA = "qa"
OWNER = "a" * 64
OTHER = "b" * 64


@pytest.fixture(autouse=True)
def chat_head(monkeypatch, isolate_agent_runtime_root):
    from hermes_constants import get_hermes_home
    monkeypatch.setenv("HERMES_HEAD_HOME", str(get_hermes_home()))


@pytest.fixture
def qa_persona(isolate_agent_runtime_root):
    """One roster persona. An isolated root ships none, so the subject of every
    test below has to be put there first."""

    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    persona = AgentPersona(
        id=PERSONA,
        display_name="QA Agent",
        role="qa",
    )
    AgentStore().save(persona)
    return persona


@pytest.fixture
def placed_agent(qa_persona):
    """An existing agent placement whose persona and chat binding must still work."""

    from agent_runtime.office import OfficeStore

    seed_workspace_record(WORKSPACE)
    OfficeStore().ensure_surface(WORKSPACE, created_by="seed")
    placement_id = "qa_open_chat_agent_2"
    reply = serve_rpc.handle_request(
        {
            "jsonrpc": "2.0",
            "id": "seed",
            "method": "runtime.agent.place",
            "params": {
                "persona_id": PERSONA,
                "placement_id": placement_id,
                "workspace_id": WORKSPACE,
                "position": [1.0, 2.0],
                "idempotency_key": "open-chat-seed",
                "display_name": "QA Agent",
            },
        }
    )
    assert "result" in reply, reply
    return reply["result"]


def rpc(method: str, params: dict) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "r", "method": method, "params": params})


def save_persona(persona_id: str, name: str) -> None:
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona

    AgentStore().save(AgentPersona(id=persona_id, display_name=name, role=persona_id))


def chat_db(session_id: str):
    from agent_runtime.chat_binding import (
        default_persona_session_db, persona_session_db_for, resolve_conversation_chat_scope)

    return persona_session_db_for(resolve_conversation_chat_scope(session_id=session_id), process=default_persona_session_db)


def place_with_chat(persona_id: str, key: str) -> dict:
    """One more instance of the existing agent, with a saved chat of its own from before the session owner."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat, ensure_persona_chat_session

    reply = rpc("runtime.agent.place", {"persona_id": persona_id, "workspace_id": WORKSPACE, "idempotency_key": key})
    assert "result" in reply, reply
    placed = reply["result"]
    chat = f"persona_chat_{placed['persona_instance_id']}_{key.encode().hex():0<12.12}"
    assert ensure_persona_chat_session(session_db=chat_db(chat), session_id=chat, persona_id=persona_id, title=key, required=True)
    bind_chat(PersonaInstanceStore(), persona_id=persona_id, persona_instance_id=placed["persona_instance_id"], session_id=chat)
    return {**placed, "default_chat_session_id": chat}
