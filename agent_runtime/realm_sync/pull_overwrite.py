"""A pull's generic overwrite: every artifact with a destination (the store-record families) written, the realm
record reconciled with local truth first.

``_overwrite_generic_families`` skips a workspace that left the pulled realm, merges the workspace and realm
records field-wise (``record_merge``) and takes a re-homed workspace out of the realm that held it here;
``_pulled_artifact_bytes`` is the realm-JSON reconciliation (authority fields, the unioned ledgers, the
install-local ``archived`` flag) the publish reads too.
"""

from __future__ import annotations

import json
from pathlib import Path

from agent_runtime.store import realm_path, workspace_path
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import Realm
from agent_runtime.realm_sync.artifacts import team_held_workspace_ids
from agent_runtime.realm_kit import SyncFamily
from agent_runtime.realm_sync.ledgers import (
    _REALM_AUTHORITY_FIELDS,
    _UNIONED_REALM_LEDGERS,
    drop_left_workspace_ids,
    forget_leaves_the_team_never_held,
    merge_deleted_workspace_ledgers,
    merge_workspace_lift_ledgers,
)
from agent_runtime.realm_kit import RealmSyncArtifact
from agent_runtime.vocabulary import canonicalize_text_bytes
from agent_runtime.realm_sync.record_merge import _load_record, merge_record_pull

__layer__ = "stores"
__all__ = ["_local_workspace_realm_id", "_overwrite_generic_families", "_pulled_artifact_bytes"]


def _overwrite_generic_families(artifacts: list[RealmSyncArtifact], *, realm: Realm) -> tuple[int, bool, list[dict[str, str]]]:
    """The generic overwrite loop: every artifact with a destination (only the
    store-record families have one — ``families.SYNC_PATH_FAMILIES``). Answers how many artifacts it
    wrote, whether it re-homed a workspace out of another realm, and the records that are not this realm's
    here (``realm_families.belongs``), which it leaves alone."""

    from agent_runtime.realm_families import RealmsOwn
    from agent_runtime.work import board_moved

    own, refused = RealmsOwn(realm.id), []
    written = 0
    moved_out = _workspaces_moved_out(artifacts, realm=realm)
    rehomed: list[tuple[str, str]] = []
    for artifact in artifacts:
        if artifact.destination in moved_out:
            continue
        held_by = _local_workspace_realm_id(artifact.destination) if artifact.kind == SyncFamily.WORKSPACE else None
        code = own.record(artifact.kind, artifact.destination.stem, _load_record(artifact.read_bytes()))
        if code is not None:
            refused.append({"key": f"{artifact.kind}:{artifact.destination.stem}", "code": code})
            continue
        artifact.destination.parent.mkdir(parents=True, exist_ok=True)
        before = artifact.destination.read_bytes() if artifact.destination.exists() else None
        # The workspace and realm records merge field-wise against their baseline (``record_merge``,
        # RT-A-TEAM-PULL-PUTS-BACK-A-WORKSPACE-OR-REALM-CHANGED-HERE): a change made here is kept.
        data = merge_record_pull(realm.id, artifact, _pulled_artifact_bytes(artifact, realm=realm))
        # Compare canonically so a CRLF local store file vs an LF published
        # artifact is not mistaken for a change (the JSON parses identically);
        # only a real content edit rewrites the destination and flags changed.
        moves = held_by not in (None, realm.id) and json.loads(data).get("realm_id") == realm.id
        left = _let_go_of_the_board(artifact.destination.stem, held_by, realm) if moves else None
        if before is None or canonicalize_text_bytes(before) != canonicalize_text_bytes(data):
            artifact.destination.write_bytes(data)
            written += 1
        # One that comes back after a realm let it go here finds its board again, too.
        if moves or (before is None and artifact.kind == SyncFamily.WORKSPACE):
            board_moved(artifact.destination.stem, left, realm)
        if held_by not in (None, realm.id) and _local_workspace_realm_id(artifact.destination) == realm.id:
            rehomed.append((artifact.destination.stem, held_by))
    return written, _leave_realms_a_pull_rehomed_from(rehomed), refused


def _let_go_of_the_board(workspace_id: str, held_by: str, realm: Realm) -> str | None:
    """The workspace was moved out of a server's realm on another computer: its board and chats here let go of the shared
    repository before the record says so (``workspace_manage.move_workspace_realm``). The server it left, or None."""
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.vocabulary import NotFound, now_iso
    from agent_runtime.shared_chats import let_go_of_the_realm
    from agent_runtime.work import WorkRefused

    try:
        server_id = RealmStore().get(held_by).server_id
    except NotFound:
        return None
    if not server_id or server_id == realm.server_id:
        return None
    try:
        # MUTATION: skip this and test_a_move_out_disconnects_the_board's other computer sends on.
        let_go_of_the_realm(workspace_id, at=now_iso(), server_id=server_id, moved=True)
    except WorkRefused as busy:
        raise RealmSyncError("workspace_board_busy", "A task is being written; pull again in a moment.",
                             retryable=True, safe_details={"workspace_id": workspace_id}) from busy
    return server_id


def _leave_realms_a_pull_rehomed_from(rehomed: list[tuple[str, str]]) -> bool:
    """A pull that wrote a workspace INTO the pulled realm takes it out of the realm that held it here.

    ``rehomed`` is ``(workspace_id, realm it named on this machine before the write)``. The pulled
    realm's record says the workspace is its own (it was not on the merged delete ledger, or the
    write would have been skipped — ``_workspaces_moved_out``): another member restored it there
    after this machine moved it out, or moved it there. One workspace has one realm, so the realm
    that held it gets the LEAVE ``move_workspace_realm`` writes (``record_deleted_workspace``) —
    off its ``workspace_ids``, onto its delete ledger — and its next publish carries that to its
    other members and machines. Without it both realms listed the workspace and both published it
    (RT-WORKSPACE-RESTORED-IN-SOURCE-AFTER-A-MOVE-SITS-IN-TWO-REALMS)."""
    if not rehomed:
        return False
    from agent_runtime.vocabulary import NotFound
    from agent_runtime.store import workspace_realm_assign_lock
    from agent_runtime.store import record_deleted_workspace

    store = RealmStore()
    wrote = False
    with workspace_realm_assign_lock():
        for workspace_id, realm_id in rehomed:
            try:
                held = store.get(realm_id)
            except NotFound:
                continue
            record_deleted_workspace(held, workspace_id)
            store.save(held)
            wrote = True
    return wrote


def _local_workspace_realm_id(path: Path) -> str | None:
    """The ``realm_id`` this machine's workspace file names, or None (no file, unreadable, realm-less)."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    value = record.get("realm_id") if isinstance(record, dict) else None
    return value if isinstance(value, str) and value else None


def _workspaces_moved_out(artifacts: list[RealmSyncArtifact], *, realm: Realm) -> set[Path]:
    """The workspace files this pull must not write: a workspace that LEFT the pulled realm.

    A workspace moved out of this realm (``move_workspace_realm``) is on the realm's delete ledger
    and lives here under ANOTHER realm. A member who had not heard of the move may still have
    published their older copy into this realm's subtree; writing it would put ``realm_id`` back
    to this realm — and the tombstone applier, last in the pull, would then delete the workspace.
    The ledger read is the MERGED one (this machine's union the incoming record's, lifts applied):
    the same bytes ``_pulled_artifact_bytes`` writes for the realm record, whichever of the two
    artifacts the loop reaches first.

    Narrow on purpose: a tombstoned workspace this machine does not hold, or holds under THIS
    realm, is still written and then removed by the tombstone applier, whose delete cascade also
    clears the boards and office the family appliers adopt in between.
    """
    ledger = set(realm.deleted_workspace_ids or [])
    realm_file = realm_path(realm.id)
    for artifact in artifacts:
        if artifact.kind == SyncFamily.REALM and artifact.destination == realm_file:
            try:
                merged = json.loads(_pulled_artifact_bytes(artifact, realm=realm).decode("utf-8"))
            except (OSError, UnicodeDecodeError, ValueError):
                break
            if isinstance(merged, dict):
                ledger = {item for item in (merged.get("deleted_workspace_ids") or []) if isinstance(item, str)}
            break
    skipped: set[Path] = set()
    for workspace_id in ledger:
        destination = workspace_path(workspace_id)
        if _local_workspace_realm_id(destination) not in (None, realm.id):
            skipped.add(destination)
    return {artifact.destination for artifact in artifacts
            if artifact.kind == SyncFamily.WORKSPACE and artifact.destination in skipped}


def _pulled_artifact_bytes(artifact: RealmSyncArtifact, *, realm: Realm) -> bytes:
    """Reconcile the incoming realm JSON with local truth during a Git pull.

    Two reconciliations, deliberately scoped differently:

    1. **Authority fields** (server-bound realms only). The realm JSON is shared
       so workspace membership can travel through Git, but a server-bound
       realm's identity/default pointer is authoritative from backend adoption.
       An older repo snapshot must never roll that pointer back.
    2. **Resurrection-guard ledgers** (every realm). ``workspace_lifts`` and
       ``deleted_workspace_ids`` are UNIONED rather than adopted, so a
       concurrent publish cannot drop a delete another member recorded (RD-11).
       Not gated on ``server_id``: a local-only realm with a sync repo loses a
       tombstone exactly the same way, and the guard is not about identity.

    3. **The archived flag, the repository and the server** (every realm) are install-local: the local value is
       kept, whatever the repo says.

    Returns the source bytes UNTOUCHED when no reconciliation changes
    anything, so a pull that reconciles nothing cannot report ``changed`` on
    re-serialization alone.
    """
    data = artifact.source.read_bytes()
    if artifact.kind != SyncFamily.REALM:
        return data
    try:
        incoming = json.loads(data.decode("utf-8"))
        current = (
            json.loads(artifact.destination.read_text(encoding="utf-8"))
            if artifact.destination.exists()
            else {}
        )
    except (OSError, UnicodeDecodeError, ValueError):
        return data
    if not isinstance(incoming, dict) or not isinstance(current, dict):
        return data
    merged = dict(incoming)
    # 3. ``archived`` is THIS machine's flag (RT-REALM-ARCHIVE-RESTORE): a pull never puts a realm
    #    away here and never brings one back. A first pull (no local record) lands it live.
    local_archived = bool(current.get("archived", False))
    if bool(incoming.get("archived", False)) != local_archived:
        merged["archived"] = local_archived
    # MUTATION: skip this and test_a_realm_without_a_server_keeps_this_computers_repository reddens.
    for field in ("sync_manifest_ref", "server_id"):
        if field in current:
            merged[field] = current[field]
    if realm.server_id:
        for field in _REALM_AUTHORITY_FIELDS:
            if field in current:
                merged[field] = current[field]
    # A workspace that left this realm here while the team's copy never named it (moved in and out, or
    # deleted, before any publish) leaves nothing behind: its leave is not unioned in, so the pull writes
    # this machine's record without it (``ledgers.forget_leaves_the_team_never_held``; the publish ships
    # the same). MUTATION: drop this call and
    # test_a_workspace_that_only_passed_through_leaves_the_realm_in_sync reddens.
    forget_leaves_the_team_never_held(current, team_held_workspace_ids(artifact.source))
    mergers = {
        "workspace_lifts": merge_workspace_lift_ledgers,
        # Reads the lift register merged one iteration earlier — the tuple's
        # order is what guarantees it is there. Falls back to the incoming and
        # local rows so the subtraction is still right if either side is the
        # only one carrying a lift.
        "deleted_workspace_ids": lambda local_rows, incoming_rows: (
            merge_deleted_workspace_ledgers(
                local_rows,
                incoming_rows,
                lifts=merged.get("workspace_lifts"),
            )
        ),
    }
    for field in _UNIONED_REALM_LEDGERS:
        if not (current.get(field) or incoming.get(field)):
            # Both empty or absent: nothing to union, and inventing the key
            # would rewrite an old member's record for no gain.
            continue
        merged[field] = mergers[field](current.get(field), incoming.get(field))
    # A workspace on the merged delete ledger is not a member: a peer who had not heard of the
    # delete (or the move out) may still list it, and adopting their list would have this realm
    # name a workspace its own ledger says left.
    drop_left_workspace_ids(merged)
    from agent_runtime.realm_families import RealmsOwn

    # Nor is one this computer holds outside the realm: one workspace has one realm.
    elsewhere = RealmsOwn(realm.id).held_elsewhere
    if elsewhere.intersection(merged.get("workspace_ids") or ()):
        merged["workspace_ids"] = [item for item in merged["workspace_ids"] if item not in elsewhere]
    if merged == incoming:
        return data
    return json.dumps(merged, indent=2, sort_keys=True, default=str).encode("utf-8")
