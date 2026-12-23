"""The history part of the chats feature: previews and applies history changes, undo and redo.

- ``history_cancellation.py``: durable refusal of an unapplied history request, serialized by its writer.
- ``history_controls.py``: native, revision-pinned history previews, the receipted undo, redo and atomic prefix branches.
- ``history_recovery.py``: admission fence for a recoverable history operation, not its outcome store.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
