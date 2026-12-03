"""The workspace and realm lists as Eternia reads them, with the active and default ids.

One builder for both readers: the snapshot frame (``SnapshotFrameBuild.frame``'s
``workspaces`` / ``active_workspace_id`` and ``realms`` / ``active_realm_id`` /
``default_realm_id``) and ``runtime.workspace.list`` / ``runtime.realm.list``
(``serve_rpc/reads.py``), so the calls and the frame never answer two lists
(RT-PKG-ETERNIA-LISTS-WORKSPACES-AND-REALMS-WITH-ONE-CALL).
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
    "read_realm_list",
    "read_workspace_list",
    "realm_list",
    "workspace_list",
]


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
    """The workspace list read on its own, from the stores the frame reads."""

    store = WorkspaceStore()
    return workspace_list(
        store.list_all(include_archived=True),
        persona_instances=offered_persona_instances(),
        active_id=store.active_id(),
    )


def read_realm_list() -> dict[str, Any]:
    """The realm list read on its own, from the stores the frame reads."""

    store = RealmStore()
    return realm_list(
        store.list_all(include_archived=True),
        workspaces=WorkspaceStore().list_all(include_archived=True),
        active_id=store.active_id(),
    )
