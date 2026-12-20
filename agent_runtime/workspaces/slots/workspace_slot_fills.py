"""This machine's fill of each slot: the local folder a declared slot is bound to here.

The fill is per workspace and private (``slot_folders[workspace][slot]`` in the machine-roots registry,
written only by :func:`write_fill`; the bind and unbind verbs that check the declaration first and
re-report are ``workspace_slot_here``). It answers the census detection watches (every slot the active
realm declares and the ones bound here), the deepest bound slot a path sits under, and the snapshot's
last-known slot state (probe-free).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import load_machine_roots, write_machine_roots
from agent_runtime.workspaces.announcements import SLOT_BOUND, SLOT_UNBOUND
from agent_runtime.workspaces.slots.workspace_slots import (
    REASON_INVALID_PATH,
    REASON_PATH_NOT_FOUND,
    SlotRefused,
    live_slots,
    load_document,
    realm_workspace_ids,
)

__layer__ = "stores"
__all__ = ["BoundSlot", "SlotCensus", "authorized_roots_bound_here", "bind_target", "bound_path", "slot_census",
           "slot_for_path", "snapshot_slots", "write_fill"]


@dataclass(frozen=True)
class BoundSlot:
    """A slot this machine fills: which workspace, which slot, the local checkout."""

    workspace_id: str
    slot: str
    path: Path


def bound_path(slot: str, *, workspace_id: str | None = None) -> Path | None:
    """This machine's fill of ``slot`` in ``workspace_id`` (``slot_folders[ws][slot]``), when bound."""

    if workspace_id is None:
        return None
    return load_machine_roots().workspace_root(workspace_id, slot)


def write_fill(slot: str, path: str | None, *, workspace_id: str) -> None:
    """THE slot fill write: ``slot_folders[ws][slot]``. It never writes a config root (plan
    machine-roots-two-halves §2.2): ``${roots.<slot>}`` reads the slot folder itself."""

    current = load_machine_roots()
    scoped = {ws: dict(slots) for ws, slots in current.workspace_roots.items()}
    fills = scoped.setdefault(str(workspace_id), {})
    if path is None:
        if fills.pop(slot, None) is None:
            return
        if not fills:
            del scoped[str(workspace_id)]
    else:
        fills[slot] = path
    write_machine_roots(dict(current.roots), workspace_roots=scoped, dry_run=False)
    from agent_runtime.store import announce_store_change

    announce_store_change(SLOT_UNBOUND if path is None else SLOT_BOUND, {"workspace_id": str(workspace_id)})


def bind_target(path: str) -> Path:
    target = Path(str(path or "")).expanduser()
    if not target.is_absolute():
        raise SlotRefused(REASON_INVALID_PATH, "a slot binds an ABSOLUTE local path")
    if not target.is_dir():
        raise SlotRefused(REASON_PATH_NOT_FOUND, f"{target} is not a directory on this machine")
    return target


@dataclass(frozen=True)
class SlotCensus:
    """What detection may watch: whether any slot is declared, and the ones bound here."""

    declared: int
    bound: tuple[BoundSlot, ...]


def slot_census() -> SlotCensus:
    """Every slot the active realm's workspaces declare, and the ones bound here."""

    declared: set[tuple[str, str]] = set()
    bound: list[BoundSlot] = []
    roots = load_machine_roots()
    for workspace_id in realm_workspace_ids():
        for name in live_slots(load_document(workspace_id)):
            declared.add((f"workspace:{workspace_id}", name))
            value = roots.workspace_root(workspace_id, name)
            if value is not None and value.is_dir():
                bound.append(BoundSlot(workspace_id, name, value))
    return SlotCensus(len(declared), tuple(bound))


def authorized_roots_bound_here() -> list[BoundSlot]:
    """Every slot bound on this machine across every workspace of the active realm (§3.6)."""

    return list(slot_census().bound)


def slot_for_path(path: Any, bound: list[BoundSlot] | tuple[BoundSlot, ...]) -> BoundSlot | None:
    """The bound slot ``path`` sits under — the DEEPEST wins; None when under none."""

    import os

    try:
        target = os.path.normcase(os.path.realpath(str(path)))
    except (OSError, ValueError):
        return None
    best: BoundSlot | None = None
    best_len = -1
    for candidate in bound:
        root = os.path.normcase(os.path.realpath(str(candidate.path)))
        if (target == root or target.startswith(root.rstrip(os.sep) + os.sep)) and len(root) > best_len:
            best, best_len = candidate, len(root)
    return best


def snapshot_slots(workspace_id: str, *, machine: str | None) -> dict[str, Any]:
    """Each declared slot's NAME + THIS machine's last-known state, for the snapshot's workspace row.

    What the workspace's 2D view renders while no serve is up (launcher plan §4). Read-only and probe-free —
    no git, no subprocess, no ``--version``: ``bound_here`` is the machine-root lookup plus one
    stat; ``status`` / ``checkout`` are this machine's LAST report in the document (null when it
    never reported, or its id is unreadable). No path and never a value: the frame crosses to
    paired devices, and ``slots.show`` is the door that carries this machine's path.
    """

    document = load_document(workspace_id)
    machines = document.get("machines") or {}
    mine = (machines.get(machine) if machine else None) or {}
    reported = mine.get("slots") or {}
    roots = load_machine_roots(refresh=False)
    slots = {}
    for name in sorted(live_slots(document)):
        last = reported.get(name) or {}
        root = roots.workspace_root(workspace_id, name)
        slots[name] = {"bound_here": root is not None and root.is_dir(),
                       "status": last.get("status"), "checkout": last.get("checkout")}
    return {"slots": slots, "reported_at": mine.get("reported_at") or None}
