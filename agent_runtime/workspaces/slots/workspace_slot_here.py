"""The slot verbs about THIS machine's fill: bind and unbind a slot's folder, replace its env fill, and show
the document with this machine's fill per slot. Each change re-reports (``workspace_slots_probe.report``).

Above the fill stores (``workspace_slot_fills``, ``workspace_slot_env``), the report and the reads ``show``
composes (``persona_slots``, ``workspace_slot_clone_home``); none of them call back.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.workspaces.slots.persona_slots import default_context_files
from agent_runtime.workspaces.slots.workspace_slot_clone_home import default_clone_paths
from agent_runtime.workspaces.slots.workspace_slot_env import fill_shape, set_slot_fill
from agent_runtime.workspaces.slots.workspace_slot_fills import bind_target, bound_path, write_fill
from agent_runtime.workspaces.slots.workspace_slot_machine import binding_machines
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
__all__ = ["bind", "set_slot_env", "show", "unbind"]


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


def show(workspace_id: str, *, load: Any) -> dict[str, Any]:
    """The document plus THIS machine's fill per slot — never another machine's path.

    ``shared_chats`` is the sessions this machine shares into the workspace's chats folder.
    ``here.<slot>.fill`` is the fill's non-secret shape (``workspace_slot_env.fill_shape``):
    env key names, tool paths, PATH head, ``.env``, venv — never an env value; null when unset.

    ``bound_here`` is true only when the bound folder exists. ``path`` is the bound root
    whenever this machine binds the slot, and ``folder_missing`` says the root is bound but
    its folder is gone — distinct from never set up here (``path`` null). ``default_context_files`` (bound
    rows only) is what loads for an instance with no pick (``persona_slots.default_context_files``). ``default_clone_path`` is where
    Clone lands by default (``workspace_slot_clone_home``), null when the slot is ready here or has no URL.
    ``load`` is the turn's context-file loader (``persona_slots.ContextLoader``).
    """

    import time

    from agent_runtime.running_work import UNKNOWN_SLOT_UNBOUND_HERE, UnknownsIndex
    document = load_document(workspace_id)
    here = {}
    for name, record in live_slots(document).items():
        path = bound_path(name, workspace_id=workspace_id)
        bound_here = bool(path and path.is_dir())
        row = {"bound_here": bound_here, "path": str(path) if path else None,
               "folder_missing": bool(path) and not bound_here, "unknowns": [],
               "fill": fill_shape(workspace_id, name)}
        if bound_here:
            # What loads with no pick, by the turn loader's own rule (the sheet's switch reads it).
            row["default_context_files"] = default_context_files(record, path, load)
        else:
            index = UnknownsIndex()
            machines = binding_machines(document, name)
            index.add(UNKNOWN_SLOT_UNBOUND_HERE,
                      f"{name}: bound on " + (", ".join(machines) if machines else "no reporting machine"), time.time())
            row["unknowns"] = index.wire()
        here[name] = row
    for name, default in default_clone_paths(workspace_id, document, here).items():
        here[name]["default_clone_path"] = default
    from agent_runtime.chats import ChatHome, shared_sessions_of

    return {"document": document, "here": here, "shared_chats": shared_sessions_of(ChatHome.workspace(workspace_id))}
