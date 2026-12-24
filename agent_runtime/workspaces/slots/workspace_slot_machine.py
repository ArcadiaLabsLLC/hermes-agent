"""Which machine a slot report belongs to: this PC's key in a slot document's ``machines`` block.

A slot document (``workspace_slots``) carries one report per machine under ``machines.<id>``, keyed by
the PC's machine id (RT-MACHINE-ID) and stamped with the namespace it came from. This module names
that key — minted (:func:`machine_id`) or read without minting (:func:`known_machine_id`, the snapshot
path writes nothing) — the namespace stamp, the store root's install id the Work writer commits as,
and on how many other machines a report says a slot is bound.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.workspaces.slots.workspace_slots import REASON_MACHINE_UNIDENTIFIED, SlotRefused

__layer__ = "stores"
__all__ = ["install_id", "known_machine_id", "machine_id", "report_namespace", "set_up_elsewhere"]


def machine_id() -> str:
    """This machine's key in ``machines.<id>``: the PC's machine id (RT-MACHINE-ID), minted once.

    Not the store root's install id — that names one namespace and a reseed re-mints it, which is
    how a workspace's only report came to sit under a dead id (RT-SLOT-MACHINE-ID-IS-NAMESPACE-INSTALL).
    Each report carries the namespace it came from as a field (:func:`report_namespace`).
    """

    from agent_runtime.install_roots import MachineIdentityUnavailable, ensure_machine_id

    try:
        return ensure_machine_id()
    except MachineIdentityUnavailable as exc:
        raise SlotRefused(REASON_MACHINE_UNIDENTIFIED, exc.state) from exc


def install_id() -> str:
    """The gateway install id of this store root — per NAMESPACE (ruling 3), minted on first use.

    The Work writer's commit identity and branch prefix: two namespaces on one PC cut worktrees of
    one shared clone, so their branch names must differ, which the machine id would not give.
    """

    from agent_runtime.install_roots import ensure_install_identity

    identity = ensure_install_identity(roots.store_root())
    if not identity.ok or not identity.install_id:
        raise SlotRefused(REASON_MACHINE_UNIDENTIFIED, identity.state)
    return str(identity.install_id)


def report_namespace() -> str:
    """The namespace a report is written from: ``HERMES_NAMESPACE``, ``base`` for the base root."""

    from agent_runtime.install_roots import BASE_ID, namespace_stamp

    return namespace_stamp() or BASE_ID


def known_machine_id() -> str | None:
    """This machine's ``machines.<id>`` key WITHOUT minting one — the snapshot path writes nothing."""

    from agent_runtime.install_roots import read_machine_id

    return read_machine_id()


def set_up_elsewhere(document: dict[str, Any], slot: str) -> str:
    """The evidence for ``slot_unbound_here``, in words a person reads: how many other machines' last report binds ``slot``.
    A report names its machine by id alone, and the id is never shown."""

    me = known_machine_id()
    # MUTATION: count this machine's own old report too and test_an_unbound_slot_says_how_many_other_computers_have_it is red.
    others = sum(machine != me and bool((((entry or {}).get("slots") or {}).get(slot) or {}).get("bound"))
                 for machine, entry in (document.get("machines") or {}).items())
    return f"set up on {others or 'no'} other computer{'' if others == 1 else 's'}"
