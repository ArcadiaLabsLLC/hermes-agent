"""Creating or deleting a chat answers what the chat list shows, so Eternia moves the row without re-reading.

Row RT-PKG-A-CHAT-CREATE-AND-DELETE-ANSWER-WITH-THE-CHATS-LIST-ROW. Through the dispatcher: a
``runtime.agent.conversation.create`` answers ``chat_row``, the very row ``runtime.persona.chat.list`` then
lists for that chat (another account's create answers only its own chat); an ok ``runtime.persona.chat.delete``
answers the removed chat's ``session_id``, and the list no longer has it.
"""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.devices.gateway_identity import ensure_install_identity
from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.test_instance_history import OTHER, OWNER
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, placed_agent, qa_persona  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def _rpc(method: str, params: dict) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "c", "method": method, "params": params},
                                    serve_rpc.RpcContext(caller=LOCAL_CONSOLE))


def _create(agent: dict, key: str, owner: str = OWNER) -> dict:
    return _rpc("runtime.agent.conversation.create", {
        "persona_id": PERSONA, "persona_instance_id": agent["persona_instance_id"], "client_scope": owner,
        "install_id": ensure_install_identity(paths.store_root()).install_id, "idempotency_key": key})


def _listed(agent: dict, owner: str = OWNER) -> list[dict]:
    reply = _rpc("runtime.persona.chat.list", {"persona_instance_id": agent["persona_instance_id"],
                                                "client_scope": owner})
    return reply["result"]["chats"]


def test_a_create_answers_the_chats_list_row(placed_agent):  # noqa: F811
    """KILLING MUTATION (seen red): ``perform_persona_instance_open_chat`` answering ``chat_row: None``."""

    created = _create(placed_agent, "first")["result"]
    same_key_other_account = _create(placed_agent, "first", owner=OTHER)["result"]

    row = created["chat_row"]
    assert row["session_id"] == created["session_id"]
    assert row["persona_instance_id"] == placed_agent["persona_instance_id"]
    assert [chat for chat in _listed(placed_agent) if chat["session_id"] == row["session_id"]] == [row]
    # The other account's create is its own chat, and its answer names none of the first account's.
    assert same_key_other_account["chat_row"]["session_id"] == same_key_other_account["session_id"]
    assert created["session_id"] not in str(same_key_other_account)


def test_a_delete_answers_the_removed_chats_id(placed_agent):  # noqa: F811
    """KILLING MUTATION (seen red): ``chat_verbs.delete`` answering another chat's ``session_id``."""

    doomed = _create(placed_agent, "doomed")["result"]["session_id"]
    kept = _create(placed_agent, "kept")["result"]["session_id"]

    deleted = _rpc("runtime.persona.chat.delete", {"session_id": doomed,
                                                   "persona_instance_id": placed_agent["persona_instance_id"],
                                                   "client_scope": OWNER})["result"]

    assert deleted["ok"] is True and deleted["session_id"] == doomed
    listed = {chat["session_id"] for chat in _listed(placed_agent)}
    assert doomed not in listed and kept in listed
