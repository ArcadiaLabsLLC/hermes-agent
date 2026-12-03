"""The workspace and realm lists as Eternia reads them, with the active and default ids.

The snapshot frame (``SnapshotFrameBuild.frame``'s ``workspaces`` / ``active_workspace_id``
and ``realms`` / ``active_realm_id`` / ``default_realm_id``) builds its rows here, and so do
the calls (``serve_rpc/reads.py``): ``runtime.workspace.list`` / ``runtime.realm.list`` answer
lean rows (:data:`WORKSPACE_LIST_FIELDS` / :data:`REALM_LIST_FIELDS`) with the same active and
default ids, every item (a person has a handful, so there is no scope and no recent-5 cut),
and ``runtime.workspace.get`` / ``runtime.realm.get`` one item's full frame row
(RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from agent_runtime.default_realm import default_realm_id
from agent_runtime.models import Realm, Workspace
from agent_runtime.persona_assignments.roster import offered_persona_instances
from agent_runtime.store.realms import RealmStore
from agent_runtime.store.rows import realm_summary, workspace_summary
from agent_runtime.store.workspaces import WorkspaceStore

__layer__ = "lanes"

__all__ = [
    "REALM_LIST_FIELDS",
    "WORKSPACE_LIST_FIELDS",
    "read_realm",
    "read_realm_list",
    "read_workspace",
    "read_workspace_list",
    "realm_list",
    "workspace_list",
]

#: A lean ``runtime.workspace.list`` row: its id, name, realm and whether it is archived.
WORKSPACE_LIST_FIELDS = ("id", "name", "realm_id", "archived")
#: A lean ``runtime.realm.list`` row: its id, name and whether it is archived.
REALM_LIST_FIELDS = ("id", "name", "archived")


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


def read_workspace_list() -> dict[str, Any]:
    """``{workspaces, active_workspace_id}``, lean: every workspace (archived too) as its
    :data:`WORKSPACE_LIST_FIELDS`, with no roster read (the full row's agent counts need one)."""

    store = WorkspaceStore()
    return {
        "workspaces": [
            {"id": item.id, "name": item.name, "realm_id": item.realm_id, "archived": bool(item.archived)}
            # MUTATION: list without the archived ones and
            # test_a_workspace_and_realm_list_row_is_the_frames_row_for_that_id reddens (the archived one is gone).
            for item in store.list_all(include_archived=True)
        ],
        "active_workspace_id": store.active_id(),
    }


def read_workspace(workspace_id: str) -> dict[str, Any] | None:
    """One workspace's full row as the frame carries it; ``None`` when no workspace has that id."""

    store = WorkspaceStore()
    workspace = next((item for item in store.list_all(include_archived=True) if item.id == workspace_id), None)
    if workspace is None:
        return None
    return workspace_summary(workspace, persona_instances=offered_persona_instances(), active_id=store.active_id())


def read_realm_list() -> dict[str, Any]:
    """``{realms, active_realm_id, default_realm_id}``, lean: every realm (archived too) as its
    :data:`REALM_LIST_FIELDS`, with no sync-sidecar or workspace read."""

    store = RealmStore()
    realms = store.list_all(include_archived=True)
    return {
        "realms": [{"id": item.id, "name": item.name, "archived": bool(item.archived)} for item in realms],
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
