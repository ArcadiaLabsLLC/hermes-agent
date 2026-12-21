"""Which repository slots an agent instance is assigned, and its primary: the assignment written on the instance
record (``assigned_slots``, ``primary_slot``, ``slots_issued_at``, the per-slot context-file picks, the shared-chat
recall switch).

The launcher's Agent Console edits it through ``runtime.persona.instance.slots.set`` / ``.show`` (owner correction
2026-10-04): the workspace side declares and fills slots and never assigns agents. Split out of the workspaces
feature's ``persona_slots`` (which keeps the slots an instance may be assigned, its primary rule and the context its
turns load) because the assignment is a write on the agents' own instance store.

* **A subset, never "all".** Every assigned name is a live slot of the instance's workspace
  (``slot_not_in_workspace``); empty means NONE. ``set`` touches one record, so assigning a slot to one agent never
  takes it from another. A slot the workspace removes is dropped from every assignment in the same write
  (:func:`drop_removed_slots`), and a primary that left is cleared.
* **The agent's own pick** (RT-SLOT-CONTEXT-FILE-PICKS): ``context_files`` overrides, per assigned slot, which
  files load (``CLAUDE.md`` / ``AGENTS.md`` toggles and one custom ``.md``).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import ERR_INVALID_PARAMS, Refusal
from agent_runtime.workspaces import (
    OVERRIDE_TOGGLE_FILES,
    bound_slot_path,
    context_files_override,
    resolve_primary,
    visible_slots,
)

__layer__ = "stores"
__all__ = [
    "SlotAssignmentRefused",
    "drop_removed_slots",
    "set_instance_recall",
    "set_instance_slots",
    "show_instance_slots",
]


REASON_SLOT_NOT_IN_WORKSPACE = "slot_not_in_workspace"
REASON_PRIMARY_NOT_ASSIGNED = "primary_not_assigned"
REASON_INSTANCE_HAS_NO_WORKSPACE = "instance_has_no_workspace"
REASON_INSTANCE_NOT_FOUND = "instance_not_found"
REASON_STALE_REVISION = "stale_revision"
REASON_INVALID_REQUEST = "invalid_request"
REASON_CONTEXT_FILES_INVALID = "context_files_invalid"


class SlotAssignmentRefused(Refusal, ValueError):
    wire_codes = dict.fromkeys((REASON_SLOT_NOT_IN_WORKSPACE, REASON_PRIMARY_NOT_ASSIGNED, REASON_CONTEXT_FILES_INVALID),
                               ERR_INVALID_PARAMS)

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


def _store():
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    return PersonaInstanceStore()


def _slot_instance(instance_id: str):
    try:
        return _store().get(instance_id)
    except (FileNotFoundError, KeyError) as exc:
        raise SlotAssignmentRefused(REASON_INSTANCE_NOT_FOUND, instance_id) from exc


def _parse_context_files(context_files: Any, slots: list[str]) -> tuple[dict[str, list[str]], dict[str, str]]:
    """``slots.set``'s ``context_files`` → ``(toggles, custom paths)``; refusals are typed.

    ``{<assigned slot>: {"files": [subset of CLAUDE.md / AGENTS.md], "custom_path": abs .md | null} | null}``.
    A slot mapped to ``null`` (or left out) has no override.
    """

    if not isinstance(context_files, dict):
        raise SlotAssignmentRefused(REASON_CONTEXT_FILES_INVALID, "context_files must be an object keyed by slot")
    toggles: dict[str, list[str]] = {}
    custom: dict[str, str] = {}
    for slot, pick in context_files.items():
        if slot not in slots:
            raise SlotAssignmentRefused(REASON_CONTEXT_FILES_INVALID, f"{slot}: not an assigned slot")
        if pick is None:
            continue
        files = pick.get("files") if isinstance(pick, dict) else None
        if not isinstance(files, list) or not all(isinstance(name, str) and name in OVERRIDE_TOGGLE_FILES
                                                  for name in files):
            raise SlotAssignmentRefused(REASON_CONTEXT_FILES_INVALID,
                                        f"{slot}: files must be a subset of {list(OVERRIDE_TOGGLE_FILES)}")
        toggles[slot] = [name for name in OVERRIDE_TOGGLE_FILES if name in files]
        path = pick.get("custom_path")
        if path is None:
            continue
        if not isinstance(path, str) or not Path(path).is_absolute() or not path.lower().endswith(".md"):
            raise SlotAssignmentRefused(REASON_CONTEXT_FILES_INVALID,
                                        f"{slot}: custom_path must be an absolute path to a .md file")
        custom[slot] = path
    return toggles, custom


def set_instance_slots(instance_id: str, slots: Any, primary: Any = None, *, issued_at: str,
                       context_files: Any = None) -> dict[str, Any]:
    """REPLACE one instance's assignment and primary; refusals are typed.

    ``context_files`` (optional) REPLACES the per-slot context override map; omitted, the
    overrides of slots still assigned are kept. Either way an unassigned slot's override leaves.
    """

    from agent_runtime.workspaces import stamp_epoch

    if not isinstance(slots, list) or not all(isinstance(name, str) and name for name in slots):
        raise SlotAssignmentRefused(REASON_INVALID_REQUEST, "slots must be a list of slot names")
    issued = stamp_epoch(issued_at)
    if issued is None:
        raise SlotAssignmentRefused(REASON_INVALID_REQUEST, "issued_at must be an ISO-8601 stamp")
    instance = _slot_instance(instance_id)
    if not instance.workspace_id:
        raise SlotAssignmentRefused(REASON_INSTANCE_HAS_NO_WORKSPACE, "the canonical persona channel has no assignment")
    declared = visible_slots(instance.workspace_id)
    unknown = [name for name in slots if name not in declared]
    if unknown:
        raise SlotAssignmentRefused(REASON_SLOT_NOT_IN_WORKSPACE, ", ".join(unknown))
    if primary is not None and primary not in slots:
        raise SlotAssignmentRefused(REASON_PRIMARY_NOT_ASSIGNED, str(primary))
    if context_files is not None:
        toggles, custom = _parse_context_files(context_files, slots)
    else:
        toggles = {k: v for k, v in (instance.slot_context_files or {}).items() if k in slots}
        custom = {k: v for k, v in (instance.slot_context_custom or {}).items() if k in toggles}
    held = instance.slots_issued_at
    if held is not None and issued < held.timestamp():
        raise SlotAssignmentRefused(REASON_STALE_REVISION, "a newer assignment already landed")
    instance.assigned_slots = list(dict.fromkeys(slots))
    instance.primary_slot = primary or None
    instance.slot_context_files = toggles
    instance.slot_context_custom = custom
    instance.slots_issued_at = datetime.fromisoformat(issued_at)
    _store().update(instance)
    return show_instance_slots(instance_id)


def set_instance_recall(instance_id: str, enabled: Any, *, issued_at: str) -> dict[str, Any]:
    """``recall_shared_workspaces`` on one instance (plan project-slots-and-shared-chats §6), on the slot clock."""

    from agent_runtime.workspaces import stamp_epoch

    if not isinstance(enabled, bool):
        raise SlotAssignmentRefused(REASON_INVALID_REQUEST, "enabled must be a boolean")
    issued = stamp_epoch(issued_at)
    if issued is None:
        raise SlotAssignmentRefused(REASON_INVALID_REQUEST, "issued_at must be an ISO-8601 stamp")
    instance = _slot_instance(instance_id)
    if not instance.workspace_id:
        raise SlotAssignmentRefused(REASON_INSTANCE_HAS_NO_WORKSPACE, "the canonical persona channel has no workspace")
    held = instance.slots_issued_at
    if held is not None and issued < held.timestamp():
        raise SlotAssignmentRefused(REASON_STALE_REVISION, "a newer assignment already landed")
    instance.recall_shared_workspaces = enabled
    instance.slots_issued_at = datetime.fromisoformat(issued_at)
    _store().update(instance)
    return show_instance_slots(instance_id)


def show_instance_slots(instance_id: str) -> dict[str, Any]:
    """``{workspace_id, slots: [{name, slot, bound_here, path, status, context_files}], primary_slot,
    primary_source, recall_shared_workspaces}`` — ``context_files`` is the slot's override (:func:`context_files_override`, ``null`` =
    today's ruling)."""

    instance = _slot_instance(instance_id)
    declared = visible_slots(instance.workspace_id) if instance.workspace_id else {}
    rows = []
    for name in instance.assigned_slots or []:
        held = declared.get(name)
        path = bound_slot_path(held, instance.workspace_id) if held else None
        bound = bool(path and path.is_dir())
        status = "bound" if bound else ("unbound_here" if held else "not_declared")
        rows.append({"name": name, "slot": held.name if held else name, "bound_here": bound,
                     "path": str(path) if bound else None, "status": status,
                     "context_files": context_files_override(instance, name)})
    primary, source = resolve_primary(instance)
    recall = bool(getattr(instance, "recall_shared_workspaces", False))
    return {"persona_instance_id": instance.id, "workspace_id": instance.workspace_id, "slots": rows,
            "primary_slot": primary, "primary_source": source,
            # The Project-edition key ``recall_shared_projects`` left this reply (RT-WS-RECALL-RENAME-S4-DROP-REPLY-KEY):
            # the launcher's switch reads this one since MC-RECALL-SWITCH-KEY-REPOINT.
            "recall_shared_workspaces": recall}


def drop_removed_slots(workspace_id: str, removed: set[str] | frozenset[str]) -> list[str]:
    """Drop ``removed`` slot keys from every instance of ``workspace_id``; returns the ids touched."""

    return _drop_where(lambda instance: instance.workspace_id == workspace_id, lambda key: key in removed)


def _drop_where(owns, drops) -> list[str]:
    store = _store()
    touched = []
    for instance in store.list_all():
        keys = list(instance.assigned_slots or [])
        if not owns(instance) or not any(drops(key) for key in keys):
            continue
        store.patch_fields(
            instance.id,
            assigned_slots=[key for key in keys if not drops(key)],
            primary_slot=None if instance.primary_slot and drops(instance.primary_slot) else instance.primary_slot,
            slot_context_files={k: v for k, v in (instance.slot_context_files or {}).items() if not drops(k)},
            slot_context_custom={k: v for k, v in (instance.slot_context_custom or {}).items() if not drops(k)},
        )
        touched.append(instance.id)
    return touched
