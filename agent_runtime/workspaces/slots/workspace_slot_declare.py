"""Declaring a workspace's slot set: the set replaced (names left out are tombstoned), every agent's
assignment and Hermes's worktrees of a removed slot dropped in the same call, and the publisher's door that
checks the realm publish right and stamps this machine's id.

Above the slot document (``workspace_slots``), the agents' assignments (``persona_slots``) and the machine key
(``workspace_slot_machine``), which it calls; none of them call back.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.workspaces.slots.persona_slots import drop_removed_slots
from agent_runtime.workspaces.slots.workspace_slot_machine import machine_id
from agent_runtime.workspaces.slots.workspace_slots import (
    _fresh_document,
    apply_declared_set,
    enforce_share_rule,
    require_publish_right,
    write_document,
)

__layer__ = "stores"
__all__ = ["declare", "declare_as_publisher"]


def declare(workspace_id: str, slots: Any, *, issued_at: str, machine: str) -> dict[str, Any]:
    """REPLACE the declared set: names missing from ``slots`` are tombstoned, never deleted.

    A slot that stays keeps its ``revision``; a tombstoned name that is declared again comes back. An ``issued_at`` older than the document's last
    declare is refused ``stale_revision`` — a retried request cannot undo a newer edit.
    The second write site is ``workspace_slots.declare_one_slot`` (one name, nothing tombstoned).
    """

    document = _fresh_document(workspace_id, issued_at)
    declared, tombstoned = apply_declared_set(document, slots, issued_at=issued_at, machine=machine)
    unshared = enforce_share_rule(document)  # a slot made local or removed unshares its categories
    document["workspace_id"] = workspace_id
    write_document(workspace_id, document)
    from agent_runtime.work import drop_worktrees

    # A removed slot leaves every assignment in the same write (build plan §3.3), and Hermes's worktrees of it.
    dropped_from = drop_removed_slots(workspace_id, frozenset(tombstoned))
    for name in tombstoned:
        drop_worktrees(workspace_id, name)
    return {"document": document, "declared": sorted(declared), "tombstoned": sorted(tombstoned),
            "categories_unshared": unshared, "assignments_dropped": dropped_from}


def declare_as_publisher(workspace_id: str, slots: Any, *, issued_at: str, credential: Any = None) -> dict[str, Any]:
    """``slots.declare``: :func:`require_publish_right`, then :func:`declare` stamped with this machine's id."""

    require_publish_right(workspace_id, credential)
    return declare(workspace_id, slots, issued_at=issued_at, machine=machine_id())
