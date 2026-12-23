"""The chats door as its consumers get it (lane w1127m-hmdoors-chats-2 close-out).

Pinned elsewhere, not repeated: every door module declares ``__layer__``
(``tests/tooling/test_fork_import_layers.py``); a missing persona id maps to ``ERR_INVALID_PARAMS`` and every code in
the refusal table is one ``serve_rpc`` declares.
Each check names the mutation it was watched red under."""

from __future__ import annotations


def test_the_upstream_checkpoint_manager_reaches_the_checkpoints_through_the_door():
    from agent.checkpoints import manager
    from agent_runtime import workspace_checkpoints

    # MUTATION: rebind manager.py's `_agent_write_evidence` to a local lambda -> the identity assert reddens.
    assert manager._agent_write_evidence is workspace_checkpoints.agent_write_evidence
    # MUTATION: drop ReviewedRestoreMixin from CheckpointManager's bases -> the subclass assert reddens.
    assert issubclass(manager.CheckpointManager, workspace_checkpoints.ReviewedRestoreMixin)
