"""The persona-assignment vocabulary: the typed reasons the lane spends. (An
instance's mode words live beside its record, in
``agent_runtime.vocabulary.persona_records``.)

Separate because every other module of the package reads these words and none
of them may own them.
"""

from __future__ import annotations

__layer__ = "models"

__all__ = [
    "CHAT_BINDING_CLEARED_REASON_DELETED",
    "CHAT_BINDING_CLEARED_REASON_MOVED",
]


CHAT_BINDING_CLEARED_REASON_DELETED = "chat_deleted"
# The chat moved to another instance of its agent (``persona_chat_move``).
CHAT_BINDING_CLEARED_REASON_MOVED = "chat_moved"
