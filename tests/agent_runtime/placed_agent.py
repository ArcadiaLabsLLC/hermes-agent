"""One agent in the roster and placed in a workspace (``qa_persona``, ``placed_agent``), two accounts, and the head home
its chats are kept under (``chat_head``, in force for every test of a file that imports it)."""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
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
