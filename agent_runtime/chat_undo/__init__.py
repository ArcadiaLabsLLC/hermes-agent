"""Undo on an operator chat: undoes, redoes or rewinds an operator chat and restores its file checkpoint.

The door of the fork feature ``chat-undo``: the serve's RPC methods and every other fork feature import only the
names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``history_cancellation.py``: durable refusal of an unapplied history request, serialized by its writer.
- ``history_controls.py``: native, revision-pinned history previews, the receipted undo, redo and atomic prefix branches.
- ``history_recovery.py``: admission fence for a recoverable history operation, not its outcome store.
- ``operator_history.py``: preview/apply history controls on one explicitly addressed operator chat.
- ``operator_history_recovery.py``: discovers an unfinished command by durable session, without client storage.
- ``operator_undo.py``: one recoverable command coordinating native file restore and chat rewind.
- ``operator_redo.py``: keeps what the last undo removed so it can be redone: previews the redo, says whether one is
  available and restores the history.
- ``undo_record.py``: the undo record's states and directions, the key it is kept under and the release of its
  recovery checkpoint, read by undo and redo.
- ``turn_changes.py``: turn-attributed changes and an exact, read-only combined undo preview.
- ``operator_checkpoints.py``: profile-scoped workspace checkpoint inspection and reviewed restoration.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "apply_operator_history": "agent_runtime.chat_undo.operator_history",
    "apply_operator_redo": "agent_runtime.chat_undo.operator_undo",
    "apply_operator_undo": "agent_runtime.chat_undo.operator_undo",
    "cancel_unapplied_history": "agent_runtime.chat_undo.operator_history_recovery",
    "list_operator_checkpoints": "agent_runtime.chat_undo.operator_checkpoints",
    "operator_checkpoint_status": "agent_runtime.chat_undo.operator_checkpoints",
    "operator_history_origin": "agent_runtime.chat_undo.operator_history",
    "operator_history_pending": "agent_runtime.chat_undo.operator_history_recovery",
    "operator_history_status": "agent_runtime.chat_undo.operator_history",
    "operator_redo": "agent_runtime.chat_undo.operator_redo",
    "operator_redo_available": "agent_runtime.chat_undo.operator_redo",
    "operator_turn_changes": "agent_runtime.chat_undo.turn_changes",
    "operator_undo": "agent_runtime.chat_undo.operator_undo",
    "operator_undo_status": "agent_runtime.chat_undo.operator_undo",
    "preview_operator_checkpoint": "agent_runtime.chat_undo.operator_checkpoints",
    "preview_operator_history": "agent_runtime.chat_undo.operator_history",
    "preview_operator_redo": "agent_runtime.chat_undo.operator_redo",
    "preview_operator_undo": "agent_runtime.chat_undo.turn_changes",
    "recover_operator_checkpoint": "agent_runtime.chat_undo.operator_checkpoints",
    "recover_operator_undo": "agent_runtime.chat_undo.operator_undo",
    "restore_operator_checkpoint": "agent_runtime.chat_undo.operator_checkpoints",
    "fence_history_operation": "agent_runtime.chat_undo.history_recovery",
    "history_controls": "agent_runtime.chat_undo.history_controls",
    "HistoryControlError": "agent_runtime.chat_undo.history_controls",
    "pending_history_operation": "agent_runtime.chat_undo.history_recovery",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
