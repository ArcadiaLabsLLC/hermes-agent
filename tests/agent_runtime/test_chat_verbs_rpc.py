"""The chat-family method twins — one implementation each, the argv row on the wire.

``runtime.persona.chat.history``, ``runtime.persona.instance.create``,
``runtime.chat.turn.resolve``, ``runtime.chat.queue_skill`` and
``runtime.persona.chat.delete`` (argv census rows 11-15).
"""

from __future__ import annotations





from agent_runtime.serve import serve_rpc
from agent_runtime.serve import ERR_INVALID_PARAMS

def _rpc(method: str, params, rid: str = "cv"):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})


# ── registration ─────────────────────────────────────────────────────────────


# ── history ──────────────────────────────────────────────────────────────────


# ── queue skill ──────────────────────────────────────────────────────────────


def test_queue_skill_refuses_unloadable_skills_and_queues_nothing(monkeypatch, isolate_agent_runtime_root):
    from agent_runtime.chats import queue_skills_next_turn
    from agent_runtime.skills import pending_skills_for_next_turn
    from tools import skills_tool

    monkeypatch.setattr(skills_tool, "find_all_skills", list)
    refused = queue_skills_next_turn(persona_id="dev", session_id="s1", skills=["missing-skill"])
    assert (refused["ok"], refused["error_kind"]) == (False, "skills_not_loadable"), refused
    assert set(refused["rejected_skills"]) == {"missing-skill"}
    assert pending_skills_for_next_turn(persona_id="dev", session_id="s1") == []


# ── turn resolve ─────────────────────────────────────────────────────────────


# ── turn resolve by the sender's own id (no turn_id) ─────────────────────────
# RT-PKG-A-CHAT-TURN-IS-ABANDONED-OR-DISMISSED-BY-THE-ID-ITS-SENDER-MINTED: a sender whose accept never
# arrived knows the chat, the instance and the id it minted, never ``turn_id``. Each turn here carries a
# turn_id unlike its client_message_id, so an answer that merely echoed the caller's id would be caught.
# The journal alone decides state eligibility. See the chat21 claims in tests/mutation_claims.json.


# ── delete and create (through the mission-chat door) ───────────────────────


# The delete's account fence (row RT-FU-DELETING-A-SAVED-CHAT-CHECKS-WHICH-ACCOUNT-IT-BELONGS-TO-AS-ARCHIVING-DOES).
# Mutation reds, run 2026-11-22 (hermes 9981dbd360) over these three and the retired-holder test in
# ``test_retired_holders_saved_chats.py``: drop ``require_session_owner`` -> other-account + retired red; read the
# owner from ``{}`` -> owner/unscoped + retired red; a malformed scope read as none -> malformed red; the verb
# passes ``client_scope=None`` -> other-account + retired red.
OWNER_SCOPE, OTHER_SCOPE = "a" * 64, "b" * 64
