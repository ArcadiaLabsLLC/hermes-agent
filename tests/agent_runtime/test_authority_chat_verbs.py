"""The serve's own chat verbs on a chat made on upstream's session authority refuse another account. A real authority makes the chat and runs its turn; the verbs are driven
through ``serve_rpc.handle_request``."""

from __future__ import annotations

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture

MINE, OTHER = "a" * 64, "b" * 64


def _call(method, **params):
    late = []
    context = RpcContext(caller=LOCAL_CONSOLE, spawn_reply=lambda reply: late.append(reply()) or True)
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
    return late[0] if late else reply


@pytest.fixture
def chat(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """``{session_id, persona_instance_id}`` of a stamped new chat with one turn, account :data:`MINE`'s."""
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, _model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path / "install"))
    seat = mint_instance("neko").id

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=seat,
                  client_scope=MINE)

    return {"session_id": authority.turn("hello there", before=stamp).session_id, "persona_instance_id": seat}


@pytest.mark.timeout(120)  # a real gateway start and a turn
def test_another_account_is_refused_by_the_goal_and_context_verbs(chat):
    session = {"session_id": chat["session_id"]}
    for method, params in (("runtime.chat.goal.status", session), ("runtime.chat.goal.set", {**session, "goal": "B's"}),
                           ("runtime.prompt_context.chat", chat), ("runtime.persona.chat.history", session)):
        assert "error" in _call(method, **params, client_scope=OTHER), method
