"""The persona-assignment vocabulary: the typed reasons the lane spends. (The
assignment state sets live beside the worker states they overlap, in
``agent_runtime.vocabulary.states``; an instance's mode words beside its record, in
``agent_runtime.vocabulary.persona_records``.)

Separate because every other module of the package reads these words and none
of them may own them.
"""

from __future__ import annotations

__layer__ = "models"

__all__ = [
    "CHAT_BINDING_CLEARED_REASON_DELETED",
    "CHAT_BINDING_CLEARED_REASON_MOVED",
    "PERSONA_ROWS_UNREADABLE",
    "_BINDING_REPAIR_REASON",
]


# Typed reasons carried on ``persona_instance.chat_binding_cleared``.
_BINDING_REPAIR_REASON = "session_missing_from_session_db"
CHAT_BINDING_CLEARED_REASON_DELETED = "chat_deleted"
# The chat moved to another instance of its agent (``persona_chat_move``).
CHAT_BINDING_CLEARED_REASON_MOVED = "chat_moved"

#: The one word the persona lane spends when an arm cannot READ the rows it was
#: asked to decide about. Minted in exactly ONE place
#: (:meth:`PersonaScanRefusal.for_scan`) so no arm can quietly reuse another
#: arm's sentence for a condition it does not describe (C16).
PERSONA_ROWS_UNREADABLE = "persona_rows_unreadable"


# S56 removed ``_worker_carries_live_binding``. It decided whether a WORKER row
# could stamp its ``task_bound`` binding onto a persona instance during
# derivation. Both of its inputs are gone: the worker session store was deleted
# (nothing can write a worker row, and the live runtime root carries no
# ``worker_sessions/`` directory at all), and ``build_snapshot`` had already
# been passing a ``workers = []`` literal into the derivation for two waves — so
# on the live tree the "carries" branch could never be taken and every persona
# fell through to the configured/idle reset. That reset left with
# ``PersonaInstanceStore.ensure_for_personas`` (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT); the 2026-07-08 regression this
# predicate was written to fix (dead workers re-stamping a settled mission onto
# the instance) cannot recur, because there are no worker rows to re-stamp from.
