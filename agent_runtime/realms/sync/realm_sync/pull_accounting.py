"""What a pull reports and the ledger it settles last: the envelope's per-family rows (``_pull_accounting``) and
the realm's workspace delete ledger applied to this machine's copies (``_apply_workspace_tombstones``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_runtime.realms.sync.realm_sync.pull import _PullRun

from agent_runtime.install_roots import paths
from agent_runtime.store import RealmStore
from agent_runtime.realms.sync.realm_sync.pull_overwrite import _local_workspace_realm_id

__layer__ = "stores"
__all__ = ["_apply_workspace_tombstones", "_pull_accounting"]


def _pull_accounting(run: _PullRun, install_results: list[Any]) -> dict[str, Any]:
    """The pull envelope's family rows, in the order the launcher has always read them."""

    rows: dict[str, Any] = {
        "board_sync": run.board.as_dict(),
        "office_sync": run.office.as_dict(),
        # Emitted UNCONDITIONALLY for the reason the two rows below are: an
        # omitted key cannot tell "this realm publishes no level" apart from
        # "this ack came from a hermes with no level family", and the launcher's
        # version-skew rule (L1/L2) has to tell those two apart. ``source: null``
        # inside it is the first of those.
        "level_sync": run.level.as_dict(),
        # Unconditional for the key above it's reason, and the launcher's adapter
        # reads it the same way: ``source: null`` says "this peer runs a hermes
        # with no map family", which is the one case where a missing catalogue
        # entry is expected rather than a defect.
        "map_sync": run.map.as_dict(),
        # Unconditional for the same reason: ``source: null`` = no shelf travelled.
        "prefab_sync": run.prefab.as_dict(),
        # Unconditional for the same reason: ``source: null`` = no shelf travelled (or an older
        # publisher). ``adopted`` not empty is Eternia's cue to re-read ``runtime.lens.recipe.list``.
        "lens_recipe_sync": run.lens_recipe.as_dict(),
        # Unconditional for the reason the two rows above are: ``source: null`` says
        # "this realm publishes no slot document" rather than "an older hermes".
        "workspace_slots_sync": run.workspace_slots.as_dict(),
        # Unconditional: an empty ``folded`` says "no shared chats here", not "an older hermes".
        "workspace_chat_fold": run.shared_chats or {"folded": [], "skipped": [], "deferred": []},
        "profile_artifact_sync": run.profile_files.as_dict(),
        # THE contract seam with the launcher (plan §6). Emitted UNCONDITIONALLY,
        # carrying ``source: null`` when the peer published no projection,
        # because the launcher's version-skew rule (L1/L2) has to tell "this peer
        # runs an older hermes" apart from "this ack came from an older hermes"
        # — and an omitted key cannot say the first one.
        "persona_instance_sync": run.instance.as_dict(),
        # Emitted UNCONDITIONALLY for the same reason as the row above: an
        # omitted key cannot tell "this peer publishes no canvas" apart from
        # "this ack came from a hermes that has no canvas family", and the
        # launcher's skew rule needs both.
        "flow_graph_sync": run.flow_graph.as_dict(),
    }
    tombstones = run.workspace_tombstones
    if tombstones["deleted"] or tombstones["archived"] or tombstones["warnings"]:
        rows["workspace_tombstones"] = tombstones
    # ``profile_sync`` carries the W-H4 rows (which profile homes this pull
    # touched/materialized) PLUS the persona-definition merge accounting PLUS the
    # profile-FILE merge accounting. Emitted whenever any half has something to
    # say — a realm that publishes persona definitions but no per-profile files
    # must still report its merge, and vice versa.
    if run.profile_files.source is not None or run.persona.source is not None:
        rows["profile_sync"] = {
            "profiles": sorted(set(run.profile_files.profiles)),
            "created": sorted(set(run.profile_files.created_profiles)),
            "personas": run.persona.as_dict(),
            "files": run.profile_files.as_dict(),
        }
    rows["skill_reconcile"] = {
        "installed": [item.skill for item in install_results],
        "changed": [item.skill for item in install_results if item.changed],
        "ok": all(item.ok for item in install_results),
    }
    return rows


def _apply_workspace_tombstones(realm_id: str) -> dict[str, list]:
    """Apply the realm's ``deleted_workspace_ids`` ledger after a pull.

    A workspace another member deleted must not survive here as a live copy —
    it would ride this member's next publish straight back into the realm.
    The ledger is the realm's own: a local workspace that names ANOTHER realm as
    its owner was moved out of this one, not deleted, and is left alone.
    Hard-delete the local copy through the store chokepoint (cascade + event);
    a copy that still owns local live-store goals degrades to ARCHIVE instead
    (evidence is never destroyed by a sync), reported as a warning.
    """
    summary: dict[str, list] = {"deleted": [], "archived": [], "warnings": []}
    try:
        realm = RealmStore().get(realm_id)  # re-read: the pull may have rewritten it
    except Exception:  # no realm, nothing to reconcile
        return summary
    ledger = list(getattr(realm, "deleted_workspace_ids", None) or [])
    if not ledger:
        return summary
    from agent_runtime.vocabulary import WorkspaceDeleteBlocked
    from agent_runtime.store import WorkspaceStore as _WorkspaceStore
    from agent_runtime.workspaces import remove_workspace

    store = _WorkspaceStore()
    for workspace_id in ledger:
        if not paths.workspace_path(workspace_id).exists():
            continue
        if _local_workspace_realm_id(paths.workspace_path(workspace_id)) not in (None, realm_id):
            # It left this realm for another one (``move_workspace_realm``): the ledger entry says
            # "gone from THIS realm", and the workspace this machine holds belongs to the other.
            continue
        try:
            remove_workspace(workspace_id, reason="realm_sync_tombstone", event_log=store.event_log)
            summary["deleted"].append(workspace_id)
        except WorkspaceDeleteBlocked as exc:
            try:
                workspace = store.get(workspace_id)
                if not workspace.archived:
                    store.archive(workspace_id)
                summary["archived"].append(workspace_id)
                summary["warnings"].append(
                    {
                        "code": "workspace_tombstone_archived",
                        "workspace_id": workspace_id,
                        "message": f"Deleted in realm but kept archived here: {exc}",
                    }
                )
            except Exception as inner:  # accounted, never silent
                summary["warnings"].append(
                    {"code": "workspace_tombstone_failed", "workspace_id": workspace_id, "message": str(inner)}
                )
        except Exception as exc:  # accounted, never silent
            summary["warnings"].append(
                {"code": "workspace_tombstone_failed", "workspace_id": workspace_id, "message": str(exc)}
            )
    return summary
