"""A chat made with no account (from the command line) is open to a scoped client and stays untagged.

Row ``RT-PKG-A-MESSAGE-SENT-FROM-ETERNIA-INTO-A-CHAT-MADE-FROM-THE-COMMAND-LINE-GOES-THROUGH`` (owner
2026-12-12): ``conversation_owner.require_session_owner`` refuses only another account's chat. Two doors take it for a
write: a call that names its account (here the standing rule), and the session owner for a connection that said whose it
is (``acting_account``), so for a message (the directory's ``openable``: ``test_instance_history``). Killing mutation:
restore the old ``expected != owner`` compare (an untagged owner ``None`` refused) -> red.
"""

from __future__ import annotations

import json
from contextlib import closing

import pytest

from agent_runtime.chats.sessions.acting_account import _require_its_own
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.upstream_doors import session_record_row
from tests.agent_runtime.chat_seed import chat_store, fixture, stored_chat

OWNER, OTHER = "a" * 64, "b" * 64


def _write(chat: str) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.persona.chat.rule.set", "params": {
        "session_id": chat, "text": "Cite sources.", "expected_revision": 0, "client_scope": OWNER}})


def test_a_scoped_write_into_an_untagged_chat_goes_through_and_leaves_it_untagged(tmp_path, monkeypatch):
    untagged = fixture(tmp_path / "home", monkeypatch, "Lone")["session_id"]
    with closing(chat_store()) as db:
        theirs = stored_chat(db, "persona_chat_personainst_builder_0123456789ab", "builder", client_scope=OTHER)

        def held(chat):
            config = json.loads(session_record_row(db, chat)["model_config"] or "{}")
            return config.get("client_scope"), (config.get("standing_rule") or {}).get("text")

        assert "result" in _write(untagged)
        _require_its_own(untagged, OWNER)
        assert held(untagged) == (None, "Cite sources.")
        assert _write(theirs)["error"]["data"]["reason"] == "conversation_owner_changed"
        with pytest.raises(ConversationOwnerError, match="conversation_owner_changed"):
            _require_its_own(theirs, OWNER)
        assert held(theirs) == (OTHER, None)
