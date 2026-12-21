"""A workspace's slots as this machine fills them, beside its shared chats (``runtime.workspace.slots.show``).

Split out of the workspaces feature's ``workspace_slot_here`` (the verbs about this machine's fill) because the show
also reads the shared chats and the running-work unknowns, which sit above the workspace records.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.workspaces import (
    binding_machines,
    bound_path,
    default_clone_paths,
    default_context_files,
    fill_shape,
    live_slots,
    load_document,
)

__layer__ = "lanes"
__all__ = ["show"]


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

    from agent_runtime.vocabulary import UNKNOWN_SLOT_UNBOUND_HERE, UnknownsIndex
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
    from agent_runtime.shared_chats import ChatHome, shared_sessions_of

    return {"document": document, "here": here, "shared_chats": shared_sessions_of(ChatHome.workspace(workspace_id))}
