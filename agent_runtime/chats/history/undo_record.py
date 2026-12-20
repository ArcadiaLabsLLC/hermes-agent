"""The operator undo record's nouns: its states and directions, the key it is kept under and the release of the
recovery checkpoint it holds. Undo and redo both read them; the command itself is ``operator_undo``.
"""
from __future__ import annotations

from enum import StrEnum

from agent_runtime.chats.history.operator_checkpoints import _checkpoint_session, _operation_key
from agent_runtime.chats.history.operator_history import _receipt_key

__layer__ = "lanes"


class UndoState(StrEnum):
    PREPARED = "prepared"
    PARTIAL = "partial"
    COMPLETED = "completed"
    ROLLED_BACK = "rolled_back"


class UndoDirection(StrEnum):
    UNDO = "undo"
    REDO = "redo"


def undo_key(params):
    """The state_meta key an operator undo or redo record is kept under."""
    return _receipt_key(params).replace("operator_history:", "operator_undo:", 1)


def release_undo_backup(params, record):
    """Release the recovery checkpoint a finished undo or redo kept for its files."""
    if (record.get("files") or {}).get("recovery_checkpoint"):
        with _checkpoint_session({**params, "workspace_path": record["plan"]["workspace_path"]}, receipt_only=True) as (identity, manager, workdir, _):
            manager.release_restore_checkpoints(_operation_key(identity, workdir, params["operation_id"]))
