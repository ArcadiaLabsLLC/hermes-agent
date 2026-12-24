"""``runtime.persona.instance.removals``: who took each of these agents off the map, for whoever read it there.

Row ``CORE-FU-YOU-ARE-TOLD-WHEN-AN-AGENT-TAKES-ANOTHER-AGENT-OFF-THE-MAP`` (Eternia). The ``agents`` notice of a removal
carries ids only (``change: retired``); this answers its words from what the removal recorded. A removed agent is
answered only where the reader reads the workspace it sat in now. One that sat in none, or in one since deleted, a live
one and an unknown one are all left out alike. Who did it goes by the same rule: another agent's name only to who may
read that agent, a device's only to the account it is paired for.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.rpc_methods.account_fence import access_check
from agent_runtime.rpc_methods.read_frames import ID_LIMIT, bad_param, client_scope_param, list_read, params_refused
from agent_runtime.serve_methods import ERR_INVALID_PARAMS, RpcContext, err, method
from agent_runtime.vocabulary import TIER_READ

__layer__ = "lanes"

__all__ = ["MAX_REMOVAL_IDS", "_runtime_persona_instance_removals"]

#: The most agents one call answers about.
MAX_REMOVAL_IDS = 50


@method("runtime.persona.instance.removals", tier=TIER_READ)
def _runtime_persona_instance_removals(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``{removals: [{persona_instance_id, agent_name, workspace_id, workspace_name, who}], complete}``. ``who`` is
    ``{kind, name, yours, account_device_id}``, null where no actor was recorded: kind ``you``, ``agent``, ``device``, ``computer`` (the one
    this Hermes runs on, or one a phone lends its agents to), ``realm`` or ``unknown``; ``yours`` says the device or
    computer is the reader's own account's, and ``account_device_id`` which of that account's list a device is. ``complete: false``: a membership could not be checked."""

    name = "runtime.persona.instance.removals"
    if (refused := params_refused(rid, name, params)) is not None:
        return refused
    if not client_scope_param(params)[0]:
        return bad_param(rid, "client_scope")
    ids = params.get("persona_instance_ids")
    if (not isinstance(ids, list) or not 0 < len(ids) <= MAX_REMOVAL_IDS
            or not all(isinstance(item, str) and item.strip() and len(item) <= ID_LIMIT for item in ids)):
        return err(rid, ERR_INVALID_PARAMS, f"persona_instance_ids must be 1-{MAX_REMOVAL_IDS} id strings.",
                   {"reason": "invalid_params", "param": "persona_instance_ids"})

    def read() -> dict:
        from agent_runtime.workspace_access import Access

        check, rows, complete = access_check(params, context), [], True
        for instance_id in dict.fromkeys(ids):
            answer, row = _removal(instance_id, check, getattr(context, "caller", None))
            complete = complete and answer is not Access.UNKNOWN
            if row is not None:
                rows.append(row)
        return {"removals": rows, "complete": complete}

    return list_read(rid, {}, context, name, read)


def _removal(instance_id: str, check, caller: Any) -> tuple[Any, dict | None]:
    from agent_runtime.agents import PersonaInstanceStore, removal_actor
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.workspace_access import Access

    store = PersonaInstanceStore()
    row, answer = _seat_of_the_removed(store, instance_id, check)
    if answer is not Access.ALLOWED:
        return answer, None
    return answer, {"persona_instance_id": instance_id, "agent_name": row.display_name or row.persona_id,
                    "workspace_id": row.workspace_id, "workspace_name": WorkspaceStore().get(row.workspace_id).name,
                    "who": _who(removal_actor(store, instance_id), check, caller, store)}


def _seat_of_the_removed(store, instance_id: str, check) -> tuple[Any, Any]:
    """The row a removed agent had, and whether the reader reads the workspace it sat in now."""

    from agent_runtime.agents import retired_instance_row
    from agent_runtime.workspace_access import Access

    row = retired_instance_row(store, instance_id)
    # The workspace itself, never ``check.placed``: that one lets every account read what sits in no workspace.
    # MUTATION: ask ``check.instance(row)`` and test_agent_removals' stranger reads one whose workspace was deleted.
    return row, Access.MISSING if row is None or not row.workspace_id else check.workspace(row.workspace_id)


def _who(actor: str | None, check, caller: Any, store) -> dict | None:
    from agent_runtime.agents import REALM_SYNC_ACTOR, UNKNOWN_ACTOR, actor_from_caller, is_operator_actor
    from agent_runtime.vocabulary import PERSONA_INSTANCE_ID_PREFIX

    reader = check.reader
    at_the_console = is_operator_actor(actor)

    def told(kind: str, name: str | None = None, yours: bool = False, device: str | None = None) -> dict:
        return {"kind": kind, "name": name, "yours": yours, "account_device_id": device}

    if not actor:
        return None
    # MUTATION: answer ``computer`` for the console too and test_agent_removals' own act is told to who did it.
    if actor != UNKNOWN_ACTOR and (reader.operator if at_the_console else actor == actor_from_caller(caller)):
        return told("you", yours=True)
    if at_the_console or actor.startswith("computer:"):
        return told("computer", yours=reader.operator or reader.own)
    if actor.startswith(("device:", "install:")):
        row = _own_device(actor, reader)
        return told("device") if row is None else told("device", row.name, True, row.account_device_id)
    if actor.startswith(PERSONA_INSTANCE_ID_PREFIX):
        return told("agent", _agent_name(actor, check, store))
    return {REALM_SYNC_ACTOR: told("realm"), UNKNOWN_ACTOR: told("unknown")}.get(actor)


def _own_device(actor: str, reader):
    """The device's row of this computer's devices list, for the account it is paired for; else ``None``."""

    from agent_runtime.devices import lookup_device, own_account_scope, peer_store_root

    kind, _, device_id = actor.partition(":")
    scope = reader.scope or (own_account_scope() if reader.operator else None)
    row = lookup_device(peer_store_root(), device_id) if kind == "device" and scope else None
    # MUTATION: answer the row to every reader and test_agent_removals' stranger reads the member's phone's.
    return row if row is not None and row.client_scope == scope else None


def _agent_name(instance_id: str, check, store) -> str | None:
    """The agent's name for a reader who may read it, live or removed since; else ``None``."""

    from agent_runtime.workspace_access import Access

    try:
        row = store.get(instance_id)
        answer = check.instance(row)
    except (OSError, ValueError, TypeError, KeyError):
        row, answer = _seat_of_the_removed(store, instance_id, check)
    # MUTATION: answer the name to every reader and test_agent_removals' stranger reads the team's agent's.
    return (row.display_name or row.persona_id) if row is not None and answer is Access.ALLOWED else None
