"""The chats door as its consumers get it (lane w1127m-hmdoors-chats-2 close-out).

Pinned elsewhere, not repeated: every door module declares ``__layer__``
(``tests/tooling/test_fork_import_layers.py``); a missing persona id maps to ``ERR_INVALID_PARAMS`` and every code in
the refusal table is one ``serve_rpc`` declares.
Each check names the mutation it was watched red under."""

from __future__ import annotations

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


def test_the_upstream_checkpoint_manager_reaches_the_checkpoints_through_the_door():
    from agent.checkpoints import manager
    from agent_runtime import workspace_checkpoints

    # MUTATION: rebind manager.py's `_agent_write_evidence` to a local lambda -> the identity assert reddens.
    assert manager._agent_write_evidence is workspace_checkpoints.agent_write_evidence
    # MUTATION: drop ReviewedRestoreMixin from CheckpointManager's bases -> the subclass assert reddens.
    assert issubclass(manager.CheckpointManager, workspace_checkpoints.ReviewedRestoreMixin)
