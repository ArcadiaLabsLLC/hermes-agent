"""Keeps every agent's chats: which session a chat is, its history and search, undo, redo and checkpoints, moving a chat, and the chats shared into a workspace.

The door of the fork feature ``chats``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``history/``: undo, redo and checkpoints: previews and applies history changes, undo and redo, and restores file
  checkpoints.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_agent_write_evidence": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "apply_operator_history": "agent_runtime.chats.history.operator_history",
    "apply_operator_redo": "agent_runtime.chats.history.operator_undo",
    "apply_operator_undo": "agent_runtime.chats.history.operator_undo",
    "cancel_unapplied_history": "agent_runtime.chats.history.operator_history_recovery",
    "checkpoint_constructor_kwargs": "agent_runtime.chats.history.checkpoint_config",
    "checkpoint_reviewed_restore": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "display_history_through": "agent_runtime.chats.history.history_controls",
    "fence_history_operation": "agent_runtime.chats.history.history_recovery",
    "get_resume_message_watermark": "agent_runtime.chats.history.history_controls",
    "history_controls": "agent_runtime.chats.history.history_controls",
    "HistoryControlError": "agent_runtime.chats.history.history_controls",
    "list_operator_checkpoints": "agent_runtime.chats.history.operator_checkpoints",
    "operator_checkpoint_status": "agent_runtime.chats.history.operator_checkpoints",
    "operator_history_origin": "agent_runtime.chats.history.operator_history",
    "operator_history_pending": "agent_runtime.chats.history.operator_history_recovery",
    "operator_history_status": "agent_runtime.chats.history.operator_history",
    "operator_redo": "agent_runtime.chats.history.operator_redo",
    "operator_redo_available": "agent_runtime.chats.history.operator_redo",
    "operator_turn_changes": "agent_runtime.chats.history.operator_turn_changes:operator_turn_changes",
    "operator_undo": "agent_runtime.chats.history.operator_undo",
    "operator_undo_status": "agent_runtime.chats.history.operator_undo",
    "pending_history_operation": "agent_runtime.chats.history.history_recovery",
    "preview_operator_checkpoint": "agent_runtime.chats.history.operator_checkpoints",
    "preview_operator_history": "agent_runtime.chats.history.operator_history",
    "preview_operator_redo": "agent_runtime.chats.history.operator_redo",
    "preview_operator_undo": "agent_runtime.chats.history.operator_turn_changes",
    "read_turn_checkpoint": "agent_runtime.chats.history.turn_checkpoints",
    "recover_operator_checkpoint": "agent_runtime.chats.history.operator_checkpoints",
    "recover_operator_undo": "agent_runtime.chats.history.operator_undo",
    "release_expired_restore_checkpoints": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "restore_operator_checkpoint": "agent_runtime.chats.history.operator_checkpoints",
    "restore_revision": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "resume_tip": "agent_runtime.chats.history.history_controls",
    "ReviewedRestoreMixin": "agent_runtime.chats.history.checkpoint_reviewed_restore",
    "TurnCheckpointRecorder": "agent_runtime.chats.history.turn_checkpoints",
    "update_meta": "agent_runtime.chats.history.history_controls",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
