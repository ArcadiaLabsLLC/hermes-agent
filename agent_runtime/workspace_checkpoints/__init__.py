"""Takes a workspace's file checkpoint each turn, so a reviewed restore can put the files back.

The door of the fork feature ``workspace-checkpoints``: upstream's checkpoint manager and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``checkpoint_config``: native checkpoint configuration under the caller's active profile.
- ``checkpoint_reviewed_restore``: reviewed restore over the native checkpoint store. The door serves the module
  itself as well as its public names.
- ``turn_checkpoints``: durable operator-turn provenance for native workspace checkpoints.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "agent_write_evidence": "agent_runtime.workspace_checkpoints.checkpoint_reviewed_restore",
    "checkpoint_configuration": "agent_runtime.workspace_checkpoints.checkpoint_config",
    "checkpoint_constructor_kwargs": "agent_runtime.workspace_checkpoints.checkpoint_config",
    "checkpoint_for_tree": "agent_runtime.workspace_checkpoints.turn_checkpoints",
    "checkpoint_reviewed_restore": "agent_runtime.workspace_checkpoints.checkpoint_reviewed_restore",
    "read_turn_checkpoint": "agent_runtime.workspace_checkpoints.turn_checkpoints",
    "release_expired_restore_checkpoints": "agent_runtime.workspace_checkpoints.checkpoint_reviewed_restore",
    "restore_revision": "agent_runtime.workspace_checkpoints.checkpoint_reviewed_restore",
    "ReviewedRestoreMixin": "agent_runtime.workspace_checkpoints.checkpoint_reviewed_restore",
    "TurnCheckpointRecorder": "agent_runtime.workspace_checkpoints.turn_checkpoints",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
