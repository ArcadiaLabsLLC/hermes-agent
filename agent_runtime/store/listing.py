"""The workspace and realm lists as Eternia reads them, with the active and default ids.

The snapshot frame (``SnapshotFrameBuild.frame``'s ``workspaces`` / ``active_workspace_id``
and ``realms`` / ``active_realm_id`` / ``default_realm_id``) builds its rows here, and so do
the calls (``serve_rpc/reads.py``): ``runtime.workspace.list`` / ``runtime.realm.list`` answer
lean rows (:data:`WORKSPACE_LIST_FIELDS` / :data:`REALM_LIST_FIELDS`) with the same active and
default ids, and ``runtime.workspace.get`` / ``runtime.realm.get`` one item's full frame row
(RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS).

Both lists answer most recent first and take a ``limit`` (owner 2026-12-04, row
RT-PKG-THE-WORKSPACE-LIST-CARRIES-WHEN-EACH-WORKSPACE-WAS-LAST-USED-AND-EACH-REALMS-DEFAULT): a
workspace by its ``last_activity_at`` (the activity sidecar's, unknown last), a realm by its
``updated_at``. The realm is the workspace list's scope: scoped, that realm's workspaces; unscoped,
only the :data:`UNSCOPED_RECENT_WORKSPACES` most recent.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from agent_runtime.default_realm import default_realm_id
from agent_runtime.models import Realm, Workspace
from agent_runtime.persona_assignments.roster import offered_persona_instances
from agent_runtime.serde import to_jsonable
from agent_runtime.store.realms import RealmStore
from agent_runtime.store.rows import realm_summary, workspace_summary
from agent_runtime.store.workspaces import WorkspaceStore
from agent_runtime.work_store.activity import read_activity

__layer__ = "lanes"

__all__ = [
    "REALM_LIST_FIELDS",
    "UNSCOPED_RECENT_WORKSPACES",
    "WORKSPACE_LIST_FIELDS",
    "read_realm",
    "read_realm_list",
    "read_workspace",
    "read_workspace_list",
    "realm_exists",
    "realm_list",
    "workspace_list",
]

#: A lean ``runtime.workspace.list`` row: its id, name, realm, whether it is archived and when it was last used.
WORKSPACE_LIST_FIELDS = ("id", "name", "realm_id", "archived", "last_activity_at")
#: A lean ``runtime.realm.list`` row: its id, name, whether it is archived and its default workspace.
REALM_LIST_FIELDS = ("id", "name", "archived", "default_workspace_id")
#: How many workspaces an unscoped ``runtime.workspace.list`` answers (owner 2026-12-04).
UNSCOPED_RECENT_WORKSPACES = 5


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


def read_workspace_list(*, realm_id: str | None = None, limit: int | None = None) -> dict[str, Any] | None:
    """``{workspaces, active_workspace_id}``, lean (:data:`WORKSPACE_LIST_FIELDS`, archived ones too, no
    roster read), most recently used first. With *realm_id*: that realm's workspaces (``None`` when no
    realm has that id); without: the :data:`UNSCOPED_RECENT_WORKSPACES` most recent. *limit* cuts either."""

    if realm_id is not None and not realm_exists(realm_id):
        return None
    store = WorkspaceStore()
    # MUTATION: drop the realm filter and test_the_workspace_list_is_scoped_by_realm_newest_first reddens.
    workspaces = [item for item in store.list_all(include_archived=True)
                  if realm_id is None or item.realm_id == realm_id]
    rows = [
        {"id": item.id, "name": item.name, "realm_id": item.realm_id, "archived": bool(item.archived),
         "last_activity_at": read_activity(item.id)["last_activity_at"]}
        # MUTATION: list without the archived ones and
        # test_a_workspace_and_realm_list_row_is_the_frames_row_for_that_id reddens (the archived one is gone).
        for item in workspaces
    ]
    rows.sort(key=lambda row: (row["last_activity_at"] or "", row["id"]), reverse=True)
    cap = UNSCOPED_RECENT_WORKSPACES if realm_id is None else len(rows)
    # MUTATION: keep every row when unscoped and test_the_workspace_list_is_scoped_by_realm_newest_first reddens.
    return {"workspaces": rows[:min(cap, limit or cap)], "active_workspace_id": store.active_id()}


def realm_exists(realm_id: str) -> bool:
    """Whether a realm (archived too) has that id: a realm-scoped list's unknown scope is ``not_found``."""

    return any(item.id == realm_id for item in RealmStore().list_all(include_archived=True))


def read_workspace(workspace_id: str) -> dict[str, Any] | None:
    """One workspace's full row as the frame carries it; ``None`` when no workspace has that id."""

    store = WorkspaceStore()
    workspace = next((item for item in store.list_all(include_archived=True) if item.id == workspace_id), None)
    if workspace is None:
        return None
    return workspace_summary(workspace, persona_instances=offered_persona_instances(), active_id=store.active_id())


def read_realm_list(*, limit: int | None = None) -> dict[str, Any]:
    """``{realms, active_realm_id, default_realm_id}``, lean: every realm (archived too) as its
    :data:`REALM_LIST_FIELDS`, most recently updated first (*limit* cuts it), with no sync-sidecar or
    workspace read."""

    store = RealmStore()
    realms = store.list_all(include_archived=True)
    ordered = sorted(realms, key=lambda item: (to_jsonable(item.updated_at) or "", item.id), reverse=True)
    return {
        "realms": [{"id": item.id, "name": item.name, "archived": bool(item.archived),
                    "default_workspace_id": item.default_workspace_id} for item in ordered[:limit or len(ordered)]],
        "active_realm_id": store.active_id(),
        "default_realm_id": default_realm_id(realms),
    }


def read_realm(realm_id: str) -> dict[str, Any] | None:
    """One realm's full row as the frame carries it; ``None`` when no realm has that id."""

    store = RealmStore()
    realm = next((item for item in store.list_all(include_archived=True) if item.id == realm_id), None)
    if realm is None:
        return None
    return realm_summary(realm, workspaces=WorkspaceStore().list_all(include_archived=True), active_id=store.active_id())
