"""A chat made with no account (from the command line) is open to a scoped client and stays untagged.

Row ``RT-PKG-A-MESSAGE-SENT-FROM-ETERNIA-INTO-A-CHAT-MADE-FROM-THE-COMMAND-LINE-GOES-THROUGH`` (owner
2026-12-12): ``conversation_owner.require_session_owner`` refuses only another account's chat, so a
scoped send into an untagged chat is answered without tagging it and another account's tagged chat stays
refused (open and the directory's ``openable``: ``test_instance_history``). Killing mutation: restore the
old ``expected != owner`` compare (an untagged owner ``None`` refused) -> red.
"""

from __future__ import annotations

from agent_runtime.serve import serve_rpc
from tests.agent_runtime.test_instance_create_client_scope import (  # noqa: F401
    OTHER,
    OWNER,
    _make,
    _owner_of,
    chat_head,
    qa_persona,
)


def _send(row: dict, scope: str, turn: str, effects: list) -> dict:
    context = serve_rpc.RpcContext(spawn_chat_turn=lambda *a: effects.append(a))
    params = dict(persona_id=row["persona_id"], persona_instance_id=row["persona_instance_id"],
                  session_id=row["default_chat_session_id"], turn_request_id=turn, message="Hello",
                  client_scope=scope)
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id=turn, method="runtime.chat.message", params=params),
                                    context)


def test_a_scoped_send_into_an_untagged_chat_goes_through_and_leaves_it_untagged(qa_persona):
    untagged = _make(display_name="Lone", idempotency_key="copy-u")["result"]
    assert _owner_of(untagged) is None
    effects: list = []
    reply = _send(untagged, OWNER, "t-untagged", effects)
    assert reply["result"]["accepted"], reply
    assert len(effects) == 1
    assert _owner_of(untagged) is None
    tagged = _make(display_name="Theirs", idempotency_key="copy-o", client_scope=OTHER)["result"]
    assert _send(tagged, OWNER, "t-theirs", effects)["error"]["data"]["reason"] == "conversation_owner_changed"
    assert len(effects) == 1

