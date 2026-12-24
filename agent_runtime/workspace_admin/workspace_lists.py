"""The workspace and realm lists as Eternia reads them, with the active and default ids.

The calls build their rows here (``rpc_methods/workspace_reads.py``): ``runtime.workspace.list`` /
``runtime.realm.list`` answer lean rows (:data:`WORKSPACE_LIST_FIELDS` / :data:`REALM_LIST_FIELDS`)
with the active and default ids, and ``runtime.workspace.get`` / ``runtime.realm.get`` one item's full row
(RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS).

The default inventory covers the install, including archived and unassigned workspaces.
A limit only cuts the requested scope. Action decisions belong to the reads.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from agent_runtime import work
from agent_runtime.agent_views import offered_persona_instances
from agent_runtime.workspace_admin.default_realm import default_realm_id
from agent_runtime.workspace_admin.realm_manage import RealmManageReason, realm_actions
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.vocabulary import NotFound, Realm, Workspace, to_jsonable
from agent_runtime.workspace_admin.workspace_manage import move_into_action, workspace_actions
from agent_runtime.workspace_admin.workspace_rows import realm_summary, workspace_card, workspace_summary
from agent_runtime.agents import placements_by_workspace
from agent_runtime.workspaces import DEFAULT_REALM_ID, known_machine_id

__layer__ = "lanes"

__all__ = [
    "REALM_LIST_FIELDS",
    "WORKSPACE_LIST_FIELDS",
    "read_realm",
    "read_realm_list",
    "read_workspace",
    "read_workspace_list",
    "realm_exists",
    "realm_list",
    "workspace_list",
]

#: A lean ``runtime.workspace.list`` row: its id, name, realm, whether it is archived, when it was last used, and
#: what Mission Control's scope band shows (its live-scoped agent count, isolation and repo slots), each under the
#: detail row's own key (RT-FU-THE-REALM-AND-WORKSPACE-LISTS-CARRY-WHAT-THE-SCOPE-BAND-SHOWS). The row also names the
#: agents placed in it (``agent_names``, by name) and counts its tasks (null while unknown), for Eternia's workspace cards.
WORKSPACE_LIST_FIELDS = ("id", "name", "realm_id", "archived", "last_activity_at", "agents", "isolation", "repo_slots",
                         "tasks_running", "needs_you")
#: A lean ``runtime.realm.list`` row: its id, name, whether it is archived, its default workspace, and what the
#: scope band shows (slug, server binding, workspace count, sync — which carries ``revoked``), as on the detail row.
#: ``rekeyed_from`` rides the list for the operator only (``AccessCheck.rekey_history``; owner 2026-12-18 "yes add
#: those fields", an exception to the 2026-12-03 lean list; row RT-PKG-THE-REALM-LIST-SAYS-WHICH-WORKSPACES-A-REALM-REKEYED).
REALM_LIST_FIELDS = ("id", "name", "archived", "default_workspace_id", "slug", "server_id", "workspaces", "sync",
                     "rekeyed_from")


def workspace_list(
    workspaces: Iterable[Workspace],
    *,
    persona_instances: Sequence[Any],
    active_id: str | None,
) -> dict[str, Any]:
    """``{workspaces, active_workspace_id}``: one ``workspace_summary`` row per workspace, archived ones too."""

    return {
        "workspaces": [
            workspace_summary(item, persona_instances=persona_instances, active_id=active_id)
            for item in workspaces
        ],
        "active_workspace_id": active_id,
    }


def realm_list(
    realms: Sequence[Realm],
    *,
    workspaces: Sequence[Workspace],
    active_id: str | None,
) -> dict[str, Any]:
    """``{realms, active_realm_id, default_realm_id}``: one ``realm_summary`` row per realm, archived ones too.

    ``default_realm_id`` is the runtime's (``default_realm.default_realm_id``), never a client's."""

    return {
        "realms": [realm_summary(item, workspaces=workspaces, active_id=active_id) for item in realms],
        "active_realm_id": active_id,
        "default_realm_id": default_realm_id(realms),
    }


def read_workspace_list(*, realm_id: str | None = None, limit: int | None = None,
                        readable: Any = None) -> dict[str, Any] | None:
    """Lean inventory and active id, scope and completeness. Archived workspaces included, most
    recently used first. With *realm_id*: that realm's workspaces (``None`` when no realm has that id); without:
    every workspace. Completeness is relative to that scope, before the requested limit.

    With *readable* (``workspaces.Readable``, an account's): only the workspaces it admits, before the limit;
    an unscoped answer's scope is ``account``, ``complete`` is false when any membership could not be checked,
    and an active workspace it may not read is null.

    A workspace or realm record that cannot be read leaves the others listed and ``complete`` false, so nothing may
    be concluded from an absence; only the operator (no *readable*) reads which workspaces, in ``unreadable``."""

    realms, lost_realms = RealmStore().scan_all()
    if realm_id is not None and not realm_exists(realm_id):
        return None
    store = WorkspaceStore()
    listed, lost = store.scan_all()
    # MUTATION: drop the realm filter and test_the_workspace_list_is_scoped_by_realm_newest_first reddens.
    workspaces = [item for item in listed
                  if (realm_id is None or item.realm_id == realm_id)
                  and (readable is None or readable.admits(item.id))]
    activity = {item.id: work.read_activity(item.id) for item in workspaces}
    # The same stamp orders the row and reaches the client, even if activity changes mid-read.
    ordered = sorted(workspaces, key=lambda item: (activity[item.id]["last_activity_at"] or "", item.id), reverse=True)
    kept = ordered if limit is None else ordered[:limit]
    instances = offered_persona_instances() if kept else []
    placed = placements_by_workspace(instances)
    # An agent of an old record may have no name of its own: its agent's id then.
    names = {instance.id: instance.display_name or instance.persona_id for instance in instances}
    machine = known_machine_id() if kept else None
    actions = workspace_actions(kept, realms)
    rows = []
    for item in kept:
        card = workspace_card(item, agent_count=len(placed.get(item.id, ())), machine=machine,
                              activity=activity[item.id])
        # MUTATION: name every agent and test_a_workspace_row_names_its_own_agents names the other workspace's.
        rows.append({**_lean(card, WORKSPACE_LIST_FIELDS), "actions": actions[item.id],
                     "agent_names": sorted((names[agent] for agent in placed.get(item.id, ())), key=str.casefold)})
    active_id = store.active_id()
    kind = "realm" if realm_id is not None else "install" if readable is None else "account"
    return {
        "workspaces": rows,
        "active_workspace_id": active_id if readable is None or readable.admits(active_id) else None,
        "scope": {"kind": kind, "realm_id": realm_id, "limit": limit},
        # MUTATION: drop the unknown arm and test_read_accounts' unreachable list answers complete.
        # MUTATION: drop the records and test_a_broken_record's operator is told the list is whole.
        "complete": len(kept) == len(ordered) and not (lost or lost_realms or (readable is not None and readable.unknown)),
        # MUTATION: answer it to every reader and test_a_broken_record's stranger learns the broken one's id.
        **({"unreadable": lost} if lost and readable is None else {}),
    }


def _lean(row: dict[str, Any], fields: Sequence[str]) -> dict[str, Any]:
    """The list row: *fields* picked from the detail row, never recomputed."""

    return {key: row[key] for key in fields}


def realm_exists(realm_id: str) -> bool:
    """Whether a realm (archived too) has that id: a realm-scoped list's unknown scope is ``not_found``. A record that
    cannot be read raises: it is not a missing one."""

    try:
        return RealmStore().get(realm_id).id == realm_id
    except NotFound:
        return False


def read_workspace(workspace_id: str) -> dict[str, Any] | None:
    """One workspace's full row plus its actions; ``None`` when no workspace has that id."""

    store = WorkspaceStore()
    try:
        workspace = store.get(workspace_id)
    except NotFound:
        return None
    row = workspace_summary(workspace, persona_instances=offered_persona_instances(), active_id=store.active_id())
    row["actions"] = workspace_actions([workspace], RealmStore().scan_all()[0])[workspace.id]
    return row


def _realm_actions(realm: Realm, workspaces: Sequence[Workspace], lost: Sequence[str], active_id: str | None,
                   default_id: str | None) -> dict:
    actions = {
        **realm_actions(realm, workspaces=workspaces, active_id=active_id, default_id=default_id),
        "move_workspace_in": move_into_action(realm),
    }
    # MUTATION: drop this and test_a_broken_record's realm is offered for archiving as an empty one.
    if lost and actions["archive"]["allowed"] and not realm.archived:
        actions["archive"] = {"allowed": False, "reason": RealmManageReason.WORKSPACE_UNREADABLE.value}
    return actions


def read_realm_list(*, limit: int | None = None, check: Any = None) -> dict[str, Any]:
    """``{realms, active_realm_id, default_realm_id}``, lean: every realm (archived too) as its
    :data:`REALM_LIST_FIELDS`, most recently updated first; *limit* cuts it, and the kept rows are then picked
    from ``realm_summary``, with the workspace store read once per call.

    *check* is the asking reader's ``AccessCheck`` (``None``: this install's own code, the operator). A reader
    that is not unbounded sees only the realms it admits, before the limit; ``complete`` says whether every
    membership was checked, and an active or default realm it may not read is null. ``rekeyed_from`` is null
    unless the reader may see re-key history (``AccessCheck.rekey_history``).

    A realm record that cannot be read leaves the others listed and ``complete`` false; only the operator reads which
    ones, in ``unreadable``. Its answer carries neither key while every record reads."""

    readable = None if check is None or check.reader.unbounded else check.readable_realms()
    history = check is None or check.rekey_history()
    store = RealmStore()
    realms, lost_realms = store.scan_all()
    shown = [item for item in realms if readable is None or readable.admits(item.id)]
    ordered = sorted(shown, key=lambda item: (to_jsonable(item.updated_at) or "", item.id), reverse=True)
    kept = ordered[:limit]
    active_id = store.active_id()
    workspaces, lost = WorkspaceStore().scan_all() if kept else ([], [])
    # While the default realm's own record cannot be read, no other one is named in its place.
    # MUTATION: drop the condition and test_a_broken_record's other realm is the default.
    default_id = None if (store.default_pointer_id() or DEFAULT_REALM_ID) in lost_realms else default_realm_id(realms)
    answer = {
        "realms": [
            {**_lean(realm_summary(item, workspaces=workspaces, active_id=active_id), REALM_LIST_FIELDS),
             **({} if history else {"rekeyed_from": None}),
             "actions": _realm_actions(item, workspaces, lost, active_id, default_id)}
            for item in kept
        ],
        "active_realm_id": active_id,
        "default_realm_id": default_id,
    }
    if readable is not None:
        answer["active_realm_id"] = active_id if readable.admits(active_id) else None
        answer["default_realm_id"] = default_id if readable.admits(default_id) else None
        answer["complete"] = not readable.unknown
    elif lost_realms:
        answer.update(complete=False, unreadable=lost_realms)
    return answer


def read_realm(realm_id: str) -> dict[str, Any] | None:
    """One realm's full row plus its actions; ``None`` when no realm has that id."""

    store = RealmStore()
    try:
        realm = store.get(realm_id)
    except NotFound:
        return None
    workspaces, lost = WorkspaceStore().scan_all()
    active_id = store.active_id()
    row = realm_summary(realm, workspaces=workspaces, active_id=active_id)
    row["actions"] = _realm_actions(realm, workspaces, lost, active_id, default_realm_id(store.scan_all()[0]))
    return row
