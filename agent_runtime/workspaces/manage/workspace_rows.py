"""The workspace and realm wire rows: one ``workspaces[]`` / ``realms[]`` row each, as the
snapshot frame, the CLI entity rows and the per-read RPCs project them.
"""

from __future__ import annotations

from agent_runtime.realm_rekey_journal import rekeyed_from
from agent_runtime.realm_sync.revocation import read_realm_shared_from
from agent_runtime.realm_sync.sidecar import read_realm_sync_sidecar
from agent_runtime.work_store.activity import read_activity
from agent_runtime.workspaces.manage.workspace_scope import exact_scoped_instance_ids
from agent_runtime.workspaces.slots.workspace_slot_fills import snapshot_slots
from agent_runtime.workspaces.slots.workspace_slot_machine import known_machine_id

__layer__ = "stores"

__all__ = [
    "realm_summary",
    "workspace_summary",
]


def workspace_summary(
    workspace,
    *,
    persona_instances=(),
    active_id: str | None = None,
) -> dict:
    """One ``workspaces[]`` row. Pinned by ``tests/agent_runtime/test_stream_contract_fixture.py`` (the
    stream goldens; regenerate with ``scripts/generate_agent_runtime_stream_fixtures.py``) and
    ``tests/hermes_cli/test_entity_row_characterization.py`` (the CLI rows re-keyed from it)."""
    roster_agent_ids = list(workspace.agent_ids or [])
    live_scoped_agent_ids = exact_scoped_instance_ids(
        persona_instances,
        workspace_id=workspace.id,
    )
    return {
        "id": workspace.id,
        "kind": "workspace",
        "name": workspace.name,
        "slug": workspace.slug,
        "realm_id": workspace.realm_id,
        # Keep the legacy ``agents``/``agent_ids`` pair internally coherent:
        # both describe exact live rows placed in this workspace.  Emitting
        # roster persona ids here made pointerless canonical operator rows look
        # workspace-scoped to older consumers, duplicating each real placement.
        # Persisted roster metadata remains available under the explicit
        # ``roster_agent_*`` contract.
        "agents": len(live_scoped_agent_ids),
        "agent_ids": live_scoped_agent_ids,
        "live_scoped_agent_count": len(live_scoped_agent_ids),
        "live_scoped_agent_ids": live_scoped_agent_ids,
        "roster_agent_count": len(roster_agent_ids),
        "roster_agent_ids": roster_agent_ids,
        # S47 removed ``"goals": len(goals)``. It counted an always-empty seed,
        # so the wire published a permanent 0 that the Launcher rendered as a
        # count and gated workspace deletion on (ledger item 5).
        "isolation": workspace.isolation,
        "max_concurrent_lanes": workspace.max_concurrent_lanes,
        "default_blueprint_id": workspace.default_blueprint_id,
        "archived": bool(workspace.archived),
        "active": workspace.id == active_id,
        "updated_at": workspace.updated_at,
        # Repo slots: each declared slot's name + THIS machine's last-known state, so
        # the workspace's 2D view has a slots table while no serve is up (build plan §3; launcher plan §4).
        # Probe-free, no path, never a value — ``slots.show`` is the live door.
        "repo_slots": snapshot_slots(workspace.id, machine=known_machine_id()),
        # Task activity for the workspace card (RT-WORKSPACE-SUMMARY-ACTIVITY): ``tasks_running``,
        # ``needs_you``, ``last_activity_at`` — the Work engine's sidecar, ONE small file read; never a
        # board walk or a git call here. ``None`` = not known on this machine (never a fake 0).
        **read_activity(workspace.id),
    }


def realm_summary(realm, *, workspaces, active_id: str | None = None) -> dict:
    workspace_ids = [workspace.id for workspace in workspaces if getattr(workspace, "realm_id", None) == realm.id]
    configured_ids = list(getattr(realm, "workspace_ids", []) or [])
    merged_ids = list(dict.fromkeys([*configured_ids, *workspace_ids]))
    return {
        "id": realm.id,
        "kind": "realm",
        "name": realm.name,
        "slug": realm.slug,
        "server_id": realm.server_id,
        "default_workspace_id": getattr(realm, "default_workspace_id", None),
        "default_workspace_name": getattr(realm, "default_workspace_name", "Default"),
        "default_workspace_version": getattr(realm, "default_workspace_version", 0),
        "workspaces": len(merged_ids),
        "workspace_ids": merged_ids,
        # Stage 43 (Decision 7): sync state comes ONLY from the cached sidecar
        # written by the `realm sync status|pull|publish` verbs — build_snapshot
        # must never shell out to git or resolve artifacts. Absent sidecar →
        # null so the launcher renders "not checked", not a fake in_sync.
        "sync": read_realm_sync_sidecar(realm.id),
        # A local realm that came from a server the member left or was removed from
        # (``realm_leave``): ``{server_id, server_name, reason, left_at}``, else null. A pure file
        # read, like the sidecar; never set on a server-bound realm.
        "shared_from": None if realm.server_id else read_realm_shared_from(realm.id),
        # Set once the local copy's re-key has run (``realm_rekey``): ``{realm_id, workspaces, agents, at}``,
        # the ids it had as the team's realm mapped old -> new. From ``at`` on it has its own agents; the
        # team's agents and their chats wait for a re-join. A file read; never set on a server-bound realm.
        "rekeyed_from": None if realm.server_id else rekeyed_from(realm.id),
        "archived": bool(realm.archived),
        "active": realm.id == active_id,
        "updated_at": realm.updated_at,
    }
