"""The chats door as its consumers get it (lane w1127m-hmdoors-chats-2 close-out).

Pinned elsewhere, not repeated: every door module declares ``__layer__``
(``tests/tooling/test_fork_import_layers.py``); a missing persona id maps to ``ERR_INVALID_PARAMS`` and every code in
the refusal table is one ``serve_rpc`` declares (``test_serve_rpc_open_chat.py``).
Each check names the mutation it was watched red under."""

from __future__ import annotations

import dataclasses

from agent_runtime import chats

RENAMED_GENERIC_NAMES = {"adopt", "bind", "reset", "close", "enabled", "digest", "facts", "fold", "share",
                         "Refusal", "Mint", "update_meta"}


def test_the_door_serves_public_specific_names_only_and_every_name_resolves():
    # MUTATION: put "_redacted" back on the door's table -> the private-name assert reddens.
    # MUTATION: add "bind" -> persona_chat_mints to the door's table -> the generic-name assert reddens.
    assert [name for name in chats.__all__ if name.startswith("_")] == []
    assert RENAMED_GENERIC_NAMES & set(chats.__all__) == set()
    for name in chats.__all__:
        getattr(chats, name)


def test_an_open_chat_refusal_crosses_the_door_as_a_kind_and_the_serve_picks_every_code():
    from agent_runtime.serve import open_chat_refusal_codes

    refusal = chats.perform_persona_instance_open_chat({}).refusal
    # MUTATION: re-add `code: int = -32602` to PersonaOpenChatRefusal -> the field set reddens.
    assert {field.name for field in dataclasses.fields(refusal)} == {"error_kind", "message", "data"}
    # MUTATION: drop KILL_ACTIVE_RETIRED from open_chat_refusal_codes' table -> the missing list reddens.
    kinds = (chats.INSTALLATION_CHANGED, chats.INVALID_CONVERSATION_OWNER, chats.PERSONA_ID_REQUIRED,
             chats.MISSION_CHAT_DOOR_UNBOUND, chats.OPEN_CHAT_PAYLOAD_MISSING, chats.KILL_ACTIVE_RETIRED)
    assert [kind for kind in kinds if kind not in open_chat_refusal_codes()] == []


def test_the_upstream_checkpoint_manager_reaches_chats_through_the_door():
    from agent.checkpoints import manager

    # MUTATION: rebind manager.py's `_agent_write_evidence` to a local lambda -> the identity assert reddens.
    assert manager._agent_write_evidence is chats.agent_write_evidence
    # MUTATION: drop ReviewedRestoreMixin from CheckpointManager's bases -> the subclass assert reddens.
    assert issubclass(manager.CheckpointManager, chats.ReviewedRestoreMixin)


def test_the_cli_reads_the_doors_own_chat_model_override():
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_request

    # MUTATION: define a local `requested_chat_model_override` in chat_request.py -> the identity assert reddens.
    assert chat_request.requested_chat_model_override is chats.requested_chat_model_override
    # MUTATION: add `_requested_chat_model_override = requested_chat_model_override` -> the name list reddens.
    assert [name for name in vars(chat_request) if "requested_chat_model_override" in name] == [
        "requested_chat_model_override"]
