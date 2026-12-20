"""The workspace writes that keep no event of their own, announced to the store listeners
(``store.announce_store_change``) so a feature above this one hears them without being called: a slot document
written, a slot bound or unbound on this machine, a workspace's files removed.

None starts with ``workspace.``: that prefix is the event log's workspace writes, which move Eternia's workspace
list; these move only what a listener here derives (the work feature's brain-path list).
"""

from __future__ import annotations

__layer__ = "models"

__all__ = ["BRAIN_PATH_INPUTS", "SLOT_BOUND", "SLOT_UNBOUND", "SLOTS_WRITTEN", "WORKSPACE_FILES_REMOVED"]

SLOTS_WRITTEN = "slots.written"
SLOT_BOUND = "slots.bound"
SLOT_UNBOUND = "slots.unbound"
WORKSPACE_FILES_REMOVED = "slots.workspace_removed"

#: Every change above: each one moves a path the brain-path list names.
BRAIN_PATH_INPUTS = frozenset({SLOTS_WRITTEN, SLOT_BOUND, SLOT_UNBOUND, WORKSPACE_FILES_REMOVED})
