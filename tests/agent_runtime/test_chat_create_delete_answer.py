"""The account chat list says which chats wait on your answer, and creating or deleting a chat answers its row.

Rows RT-PKG-THE-ACCOUNT-CHAT-LIST-SAYS-WHICH-CHATS-WAIT-ON-YOUR-ANSWER-AND-A-NEW-CHAT-ANSWERS-WITH-ITS-ROW and
RT-PKG-A-CHAT-CREATE-AND-DELETE-ANSWER-WITH-THE-CHATS-LIST-ROW. Through the dispatcher: both creates
(``runtime.agent.conversation.create``, ``open_chat`` with ``new_session``) answer ``chat_row``, the very row
``runtime.operator.conversation.list`` then shows; that list's rows carry ``clarify_token`` while the chat waits
on a question, ``None`` once answered or dismissed; an ok ``runtime.persona.chat.delete`` answers the removed
chat's ``session_id``, and the list no longer has it.
"""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.test_operator_conversation_attachment import ask
from tests.agent_runtime.test_clarify_dismiss import _dismiss
from tests.agent_runtime.test_instance_history import OTHER, OWNER, read_history
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, placed_agent, qa_persona  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def _rpc(method: str, params: dict) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "c", "method": method, "params": params},
                                    serve_rpc.RpcContext(caller=LOCAL_CONSOLE))


def _install() -> str:
    return ensure_install_identity(roots.store_root()).install_id


def _create(agent: dict, key: str, owner: str = OWNER) -> dict:
    return _rpc("runtime.agent.conversation.create", {
        "persona_id": PERSONA, "persona_instance_id": agent["persona_instance_id"], "client_scope": owner,
        "install_id": _install(), "idempotency_key": key})


def _listed(agent: dict, owner: str = OWNER) -> list[dict]:
    reply = _rpc("runtime.persona.chat.list", {"persona_instance_id": agent["persona_instance_id"],
                                                "client_scope": owner})
    return reply["result"]["chats"]


def _account_row(session_id: str, owner: str = OWNER) -> list[dict]:
    rows = read_history(client_scope=owner, persona_id=PERSONA)["result"]["conversations"]
    return [row for row in rows if row["session_id"] == session_id]


def test_a_create_answers_its_account_list_row(placed_agent):  # noqa: F811
    """KILLING MUTATION (seen red): ``perform_persona_instance_open_chat`` answering ``chat_row: None``."""

    created = _create(placed_agent, "first")["result"]
    opened = _rpc("runtime.persona.instance.open_chat", {
        "persona_id": PERSONA, "persona_instance_id": placed_agent["persona_instance_id"], "client_scope": OWNER,
        "install_id": _install(), "new_session": True, "idempotency_key": "second"})["result"]
    other = _create(placed_agent, "first", owner=OTHER)["result"]
    unscoped = _rpc("runtime.persona.instance.open_chat", {
        "persona_id": PERSONA, "persona_instance_id": placed_agent["persona_instance_id"],
        "new_session": True, "idempotency_key": "third"})["result"]

    # Both creates answer the very row the account list then shows, in its shape.
    for answer in (created, opened):
        assert answer["chat_row"]["install_id"] == _install()
        assert _account_row(answer["session_id"]) == [answer["chat_row"]]
    # Another account's create is its own chat, and names none of the first account's.
    assert _account_row(other["session_id"], owner=OTHER) == [other["chat_row"]]
    assert created["session_id"] not in str(other)
    # No client_scope: the account list would refuse, so no row.
    assert unscoped["chat_row"] is None


def test_the_account_list_says_which_chat_waits_on_your_answer(placed_agent):  # noqa: F811
    """KILLING MUTATION (seen red): ``_project_instance_history`` stamping ``clarify_token=None``."""

    asked, answered, quiet = (_create(placed_agent, key)["result"]["session_id"] for key in ("a", "b", "c"))
    tickets = {chat: ask(chat, "Which branch?", instance_id=placed_agent["persona_instance_id"])
               for chat in (asked, answered)}

    def tokens() -> dict[str, str | None]:
        return {chat: _account_row(chat)[0]["clarify_token"] for chat in (asked, answered, quiet)}

    assert tokens() == {asked: tickets[asked], answered: tickets[answered], quiet: None}
    # The same token the persona chat list's row carries for that chat.
    assert [chat["clarify_token"] for chat in _listed(placed_agent) if chat["session_id"] == asked] == [
        tickets[asked]]
    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(session_id=answered, client_message_id="answer-1", turn_id="answer-1",
                              state="executing", elements=[{"kind": "segment", "text": "main"}])
    assert tokens() == {asked: tickets[asked], answered: None, quiet: None}
    assert _dismiss(asked, tickets[asked])["result"]["outcome"] == "dismissed"
    assert tokens() == {asked: None, answered: None, quiet: None}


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
