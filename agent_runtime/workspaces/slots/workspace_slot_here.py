"""The slot verbs about THIS machine's fill: bind and unbind a slot's folder and replace its env fill. Each change
re-reports (``workspace_slots_probe.report``). Showing the document with this machine's fill per slot, beside the
workspace's shared chats, is workspace-admin's ``workspace_slot_show``.

Above the fill stores (``workspace_slot_fills``, ``workspace_slot_env``) and the report; none of them call back.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.workspaces.slots.workspace_slot_env import fill_shape, set_slot_fill
from agent_runtime.workspaces.slots.workspace_slot_fills import bind_target, write_fill
from agent_runtime.workspaces.slots.workspace_slot_repo_recipe import slot_recipe
from agent_runtime.workspaces.slots.workspace_slots import (
    REASON_SLOT_NOT_DECLARED,
    SlotRefused,
    live_slots,
    load_document,
    secret_keys,
)
from agent_runtime.workspaces.slots.workspace_slots_probe import report

__layer__ = "stores"
__all__ = ["bind", "set_slot_env", "unbind"]


def bind(workspace_id: str, slot: str, path: str, *, issued_at: str) -> dict[str, Any]:
    """Bind ``slot`` on THIS machine for ``workspace_id`` through the single write site (``workspace_slot_fills.write_fill``).

    A checkout whose remote does not match the declaration still binds (call 8c): the
    report carries ``checkout: remote_mismatch`` as a typed warning.
    """

    if slot not in live_slots(load_document(workspace_id)):
        raise SlotRefused(REASON_SLOT_NOT_DECLARED, f"{workspace_id} declares no slot {slot!r}")
    target = bind_target(path)
    write_fill(slot, str(target), workspace_id=workspace_id)
    row = report(workspace_id, fresh_binds=frozenset({slot}))["slots"].get(slot, {})
    warnings = ["remote_mismatch"] if row.get("checkout") == "remote_mismatch" else []
    return {"slot": slot, "bound_here": True, "path": str(target), "report": row, "warnings": warnings, "issued_at": issued_at}


def unbind(workspace_id: str, slot: str) -> dict[str, Any]:
    """Clear this machine's folder link without deleting the checkout or the slot."""
    if slot not in live_slots(load_document(workspace_id)):
        raise SlotRefused(REASON_SLOT_NOT_DECLARED, f"{workspace_id} declares no slot {slot!r}")
    write_fill(slot, None, workspace_id=workspace_id)
    report(workspace_id)
    return {"slot": slot, "bound_here": False}


def set_slot_env(workspace_id: str, slot: str, *, env: Any = None, tool_paths: Any = None, path_prepend: Any = None,
                 dotenv: Any = None, venv: Any = None, issued_at: str, env_keep: Any = None,
                 skipped: Any = None) -> dict[str, Any]:
    """``slot.env.set``: replace a DECLARED slot's fill (its recipe's secret keys refused), re-report, and answer
    the stored key names, the slot's report row, the non-secret fill shape and the kept names with no stored value
    (the editor's view was stale; not an error)."""

    if live_slots(load_document(workspace_id)).get(slot) is None:
        raise SlotRefused(REASON_SLOT_NOT_DECLARED, slot)
    fill = set_slot_fill(workspace_id, slot, env=env, tool_paths=tool_paths, path_prepend=path_prepend, dotenv=dotenv,
                         venv=venv, secret_keys=secret_keys(slot_recipe(workspace_id, slot)), issued_at=issued_at,
                         env_keep=env_keep, skipped=skipped)
    row = report(workspace_id)["slots"].get(slot, {})
    return {"slot": slot, "env_keys": sorted(fill.env), "tool_paths": sorted(fill.tool_paths),
            "path_prepend": len(fill.path_prepend), "report": row, "fill": fill_shape(workspace_id, slot),
            "env_keep_missing": sorted(set(env_keep or ()) - set(fill.env))}
