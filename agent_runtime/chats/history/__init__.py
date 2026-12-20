"""The history part of the chats feature: previews and applies history changes, undo and redo, and restores file checkpoints.

- ``checkpoint_config.py``: native checkpoint configuration under the caller's active profile.
- ``checkpoint_reviewed_restore.py``: reviewed restore over the native checkpoint store.
- ``history_cancellation.py``: durable refusal of an unapplied history request, serialized by its writer.
- ``history_controls.py``: native, revision-pinned history previews, the receipted undo, redo and atomic prefix branches.
- ``history_recovery.py``: admission fence for a recoverable history operation, not its outcome store.
- ``operator_checkpoints.py``: profile-scoped workspace checkpoint inspection and reviewed restoration.
- ``operator_history.py``: preview/apply history controls on one explicitly addressed operator chat.
- ``operator_history_recovery.py``: discover an unfinished command by durable session, without client storage.
- ``operator_redo.py``: keeps what the last undo removed so it can be redone: previews the redo, says whether one
  is available and restores the history.
- ``operator_turn_changes.py``: turn-attributed changes and an exact, read-only combined undo preview.
- ``operator_undo.py``: one recoverable command coordinating native file restore and chat rewind.
- ``undo_record.py``: the undo record's states and directions, the key it is kept under and the release of its
  recovery checkpoint, read by undo and redo.
- ``turn_checkpoints.py``: durable operator-turn provenance for native workspace checkpoints.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
