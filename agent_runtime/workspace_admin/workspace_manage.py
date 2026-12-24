"""Managing a workspace that already exists — ONE implementation per verb, two doors each.

``harness workspace unarchive`` / ``runtime.workspace.unarchive`` (RT-WORKSPACE-UNARCHIVE) call
:func:`unarchive_workspace`; ``harness workspace move-realm`` / ``runtime.workspace.move_realm``
(RT-WORKSPACE-MOVE-REALM) call :func:`move_workspace_realm`. Each function decides, writes through the stores, and RAISES
:class:`WorkspaceManageRefused` with a typed reason for its door to render; a client draws the
refusal, it never pre-judges one.

Pinned by ``tests/agent_runtime/test_workspace_manage.py``.
"""
from __future__ import annotations

import shutil
from collections.abc import Sequence
from enum import StrEnum
from typing import Any

from agent_runtime.workspaces import DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID
from agent_runtime.store import workspace_path
from agent_runtime.office import office_dir
from agent_runtime.vocabulary import NotFound, Realm, Refusal, Workspace, WorkspaceDeleteBlocked
from agent_runtime.store import (
    EventLog,
    emit_store_event,
    office_lock,
    workspace_realm_assign_lock,
)
from agent_runtime.store import announce_store_change
from agent_runtime.workspaces import WORKSPACE_FILES_REMOVED
from agent_runtime.workspace_admin.scope_activation import reconcile_active_workspace_to_realm, workspace_row
from agent_runtime.store import RealmStore, WorkspaceStore, lift_deleted_workspace, record_deleted_workspace

__layer__ = "lanes"
__all__ = [
    "move_into_action", "workspace_actions",
    "WorkspaceManageReason", "WorkspaceManageRefused", "archive_workspace", "delete_workspace",
    "move_workspace_realm", "remove_workspace", "rename_workspace", "unarchive_workspace",
]


class WorkspaceManageReason(StrEnum):
    INVALID = "invalid_request"
    WORKSPACE_NOT_FOUND = "workspace_not_found"
    REALM_ARCHIVED = "realm_archived"
    REALM_NOT_FOUND = "realm_not_found"
    WORKSPACE_ARCHIVED = "workspace_archived"
    #: The workspace is its realm's default (or the reserved ``ws_default``): it stays — the word
    #: :func:`remove_workspace` refuses with.
    REALM_DEFAULT = "realm_default_workspace"
    #: The realm that owns it is server-bound: its workspaces are shared through realm sync, and a
    #: move out removes the workspace for every member of that realm who is not in the target. The
    #: caller must say so by naming that realm (``confirm_leave_realm`` = its id or its name); the
    #: refusal carries ``owner_realm_id`` and ``owner_realm_name`` for the client's confirm dialog
    #: (RT-WORKSPACE-MOVE-OUT-OF-SERVER-REALM).
    CONFIRM_LEAVE = "workspace_move_confirm_required"
    #: A task of its board is being written this moment, so the board could not let go of the shared repository:
    #: nothing was moved, and the same move goes through once that write is done.
    BOARD_BUSY = "workspace_board_busy"


class WorkspaceManageRefused(Refusal, ValueError):
    def __init__(self, reason: WorkspaceManageReason, **details: str):
        self.reason = reason
        self.details = details
        super().__init__(reason.value)


def _clean_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256 or any(ord(c) < 32 for c in value):
        raise WorkspaceManageRefused(WorkspaceManageReason.INVALID)
    return value.strip()


def _managed_workspace(workspaces: WorkspaceStore, workspace_id: Any):
    try:
        return workspaces.get(_clean_id(workspace_id))
    except NotFound:
        raise WorkspaceManageRefused(WorkspaceManageReason.WORKSPACE_NOT_FOUND) from None


def rename_workspace(workspace_id: Any, name: Any) -> tuple[dict, dict]:
    """``harness workspace rename`` / ``runtime.workspace.rename``: ``(workspace_row, {})``.

    Refused ``invalid_request`` for a blank or non-string name (the store would
    otherwise keep a nameless workspace) and ``workspace_not_found``.
    """
    if not isinstance(name, str) or not name.strip():
        raise WorkspaceManageRefused(WorkspaceManageReason.INVALID)
    workspaces = WorkspaceStore()
    workspace = _managed_workspace(workspaces, workspace_id)
    return workspace_row(workspaces.rename(workspace.id, name)), {}


def archive_workspace(workspace_id: Any) -> tuple[dict, dict]:
    """``harness workspace archive`` / ``runtime.workspace.archive``: ``(workspace_row(full), {})``.
    Reversible (:func:`unarchive_workspace`); its content stays on disk."""
    workspaces = WorkspaceStore()
    workspace = _managed_workspace(workspaces, workspace_id)
    return workspace_row(workspaces.archive(workspace.id), full=True), {}


def remove_workspace(
    workspace_id: str, *, reason: str = "operator_delete", event_log: EventLog | None = None
) -> dict:
    """Hard-delete a workspace and cascade its scoped content stores.

    The single write chokepoint for workspace deletion (archive stays the
    reversible path). Guards, in order:

    - ``realm_default_workspace`` — a SERVER-bound realm's default pointer
      is backend-adoption authority; promote another default first. A
      local realm's default pointer is local truth and is cleared here.

    Cascade: the workspace JSON, its Mission Office subtree. A realm-bound delete also rewrites realm
    membership and records the id in the realm's ``deleted_workspace_ids``
    resurrection-guard ledger, so realm sync propagates the removal
    instead of letting another member's surviving copy republish it.
    Emits ``workspace.deleted`` (Stage 12: the mutation must ride its own
    event or stay invisible to the watermark-gated consumers).
    """
    workspaces = WorkspaceStore(event_log=event_log)
    item = workspaces.get(workspace_id)
    realm: Realm | None = None
    if item.realm_id:
        try:
            realm = RealmStore(event_log=workspaces.event_log).get(item.realm_id)
        except NotFound:
            realm = None
    if realm is not None and realm.server_id and realm.default_workspace_id == item.id:
        raise WorkspaceDeleteBlocked(
            "realm_default_workspace",
            "This workspace is the realm's default; promote another default workspace first.",
            safe_details={"realm_id": realm.id},
        )

    # Cascade content stores under their own write locks so a concurrent
    # office write cannot interleave with the removal.
    with office_lock(item.id):
        shutil.rmtree(office_dir(item.id), ignore_errors=True)

    if realm is not None:
        record_deleted_workspace(realm, item.id)
        if realm.default_workspace_id == item.id:
            # Only reachable for local realms — the server-bound case is
            # guarded above.
            realm.default_workspace_id = None
        RealmStore(event_log=workspaces.event_log).save(realm, emit_event=False)
        emit_store_event(
            workspaces.event_log,
            "realm.updated",
            {"realm_id": realm.id, "change": "workspace_deleted"},
            domain="store",
        )

    workspace_path(item.id).unlink(missing_ok=True)
    announce_store_change(WORKSPACE_FILES_REMOVED, {"workspace_id": item.id})
    if workspaces.active_id() == item.id:
        # Clear the dangling pointer; verb-layer callers may re-reconcile
        # to the realm's default afterwards.
        workspaces.set_active(None)
    emit_store_event(
        workspaces.event_log,
        "workspace.deleted",
        {
            "workspace_id": item.id,
            "name": item.name,
            "realm_id": item.realm_id,
            "reason": reason,
        },
        domain="store",
    )
    return {
        "id": item.id,
        "name": item.name,
        "realm_id": item.realm_id,
        "deleted": True,
    }


def delete_workspace(workspace_id: Any) -> tuple[dict, dict]:
    """``harness workspace delete`` / ``runtime.workspace.delete``: ``(deleted_row, {})``.

    The cascade (:func:`remove_workspace`; its guards raise
    ``WorkspaceDeleteBlocked`` with a typed ``code``), then the active pointer:
    deleting the ACTIVE workspace falls back to its realm's default (the realm
    switch's reconcile) instead of leaving a cleared pointer. The reconcile is
    best-effort; the delete already landed.
    """
    workspaces = WorkspaceStore()
    workspace = _managed_workspace(workspaces, workspace_id)
    was_active = workspaces.active_id() == workspace.id
    row = remove_workspace(workspace.id)
    if was_active and workspace.realm_id:
        try:
            reconcile_active_workspace_to_realm(RealmStore().get(workspace.realm_id))
        except Exception:  # pointer reconcile is best-effort; the delete already landed
            pass
    return row, {}


def unarchive_workspace(workspace_id: Any) -> tuple[dict, bool]:
    """Bring an archived workspace back. Returns ``(workspace_row(full), restored)``; ``restored`` is
    False when it was not archived (nothing written).

    Refused ``realm_archived`` (with ``realm_id``) while the realm that owns it is archived: the
    workspace would come back where no selector lists it. A restore also lifts the workspace off its
    realm's delete ledger (``lift_deleted_workspace``) and heals a missing ``workspace_ids`` entry —
    a copy realm sync archived because another member deleted it (``workspace_tombstone_archived``)
    would otherwise be archived again by the next pull. It moves no active pointer.
    """
    workspaces, realms = WorkspaceStore(), RealmStore()
    with workspace_realm_assign_lock():
        workspace = _managed_workspace(workspaces, workspace_id)
        realm = None
        if workspace.realm_id:
            try:
                realm = realms.get(workspace.realm_id)
            except NotFound:
                realm = None
        if workspace.archived and realm is not None:
            _require_live_realm(realm)
        restored = bool(workspace.archived)
        if restored:
            workspace = workspaces.unarchive(workspace.id)
            if realm is not None:
                realm_changed = lift_deleted_workspace(realm, workspace.id)
                if workspace.id not in realm.workspace_ids:
                    realm.workspace_ids.append(workspace.id)
                    realm_changed = True
                if realm_changed:
                    realms.save(realm)
    return workspace_row(workspace, full=True), restored


def _names_realm(confirm: Any, realm) -> bool:
    """Whether ``confirm`` is the realm's id, or its name (case and outer spaces aside)."""
    if not isinstance(confirm, str) or not confirm.strip():
        return False
    said = confirm.strip()
    return said == realm.id or said.casefold() == str(realm.name or "").strip().casefold()


def _require_live_realm(realm: Realm) -> None:
    if realm.archived:
        raise WorkspaceManageRefused(WorkspaceManageReason.REALM_ARCHIVED, realm_id=realm.id)


def move_into_action(realm: Realm) -> dict:
    """The destination half of a move, also required when restoring an archived workspace."""
    try:
        _require_live_realm(realm)
    except WorkspaceManageRefused as exc:
        return {"allowed": False, "reason": exc.reason.value, **exc.details}
    return {"allowed": True, "reason": None}


def _check_move_out(
    workspace: Workspace, sources: list[Realm], *, target_id: str | None = None,
    confirm: Any = None, credential: Any = None, membership: Any = None,
) -> tuple[str | None, list[Realm]]:
    """Admission for leaving the sources. A list asks about a different, as yet unchosen target."""
    if workspace.archived:
        raise WorkspaceManageRefused(WorkspaceManageReason.WORKSPACE_ARCHIVED)
    leaving = target_id is None or workspace.realm_id != target_id
    if workspace.id == DEFAULT_WORKSPACE_ID and leaving:
        raise WorkspaceManageRefused(WorkspaceManageReason.REALM_DEFAULT, realm_id=workspace.realm_id or DEFAULT_REALM_ID)
    for source in sources:
        if source.default_workspace_id == workspace.id:
            raise WorkspaceManageRefused(WorkspaceManageReason.REALM_DEFAULT, realm_id=source.id)
    from_id = workspace.realm_id if workspace.realm_id and leaving else sources[0].id if sources else None
    shared = [source for source in sources if source.server_id]
    if shared:
        _admit_leaving_shared_realms(shared, from_id, confirm, credential, membership)
    return from_id, shared


def _move_out_action(workspace: Workspace, sources: list[Realm]) -> dict:
    try:
        _check_move_out(workspace, sources)
    except WorkspaceManageRefused as exc:
        return {"allowed": False, "reason": exc.reason.value, **exc.details}
    return {"allowed": True, "reason": None}


def _move_sources(workspaces: Sequence[Workspace], realms: Sequence[Realm]) -> dict[str, list[Realm]]:
    """Index both membership directions once. Preserve store order for multi-source refusals."""
    homed: dict[str, set[str]] = {}
    for item in workspaces:
        if item.realm_id:
            homed.setdefault(item.realm_id, set()).add(item.id)
    sources: dict[str, list[Realm]] = {item.id: [] for item in workspaces}
    for realm in realms:
        for key in homed.get(realm.id, set()).union(realm.workspace_ids or ()):
            if key in sources:
                sources[key].append(realm)
    return sources


def workspace_actions(workspaces: Sequence[Workspace], realms: Sequence[Realm]) -> dict[str, dict]:
    """Source decisions before confirmation. A shared move still requires authorization at write time."""
    owners = {realm.id: realm for realm in realms}
    sources = _move_sources(workspaces, realms)
    actions = {}
    for item in workspaces:
        owner = owners.get(item.realm_id) if item.realm_id else None
        actions[item.id] = {
            "archive": {"allowed": True, "reason": None},
            "unarchive": move_into_action(owner) if item.archived and owner else {"allowed": True, "reason": None},
            "move_realm": _move_out_action(item, sources[item.id]),
        }
    return actions


def move_workspace_realm(workspace_id: Any, realm_id: Any, *, confirm_leave_realm: Any = None,
                         credential: Any = None, membership: Any = None) -> tuple[dict, dict]:
    """Move a workspace into ``realm_id``. Returns ``(workspace_row, flags)`` with ``flags`` =
    ``{moved, from_realm_id, active_workspace_id, publish_owed, board_disconnected, chats_unshared}``: ``moved`` is False when that realm
    already owned it whole (nothing written); ``from_realm_id`` is the realm it left (None for a
    realm-less one); ``active_workspace_id`` is the active pointer after the reconcile;
    ``publish_owed`` is the server-bound realms this move changed, in the order to publish them;
    ``board_disconnected`` is True when the workspace's task board had the repository of the server's realm it left
    and no longer syncs, ``chats_unshared`` how many chats this machine shared there and shares no more
    (:func:`_board_before_a_move`).

    The rules, all decided here:

    * the target must exist and be live (``realm_not_found`` / ``realm_archived``); an archived
      workspace is restored first (``workspace_archived``);
    * a realm's default workspace — and the reserved ``ws_default`` — never leaves its realm
      (``realm_default_workspace``, with ``realm_id``);
    * moving INTO a server-bound realm is how a local workspace gets shared; it lifts the target's
      delete ledger for the id;
    * moving OUT of a SERVER-BOUND realm removes the workspace for the team — every member of that
      realm who is not also a member of the target loses it at their next pull (their copy is
      deleted, or kept archived when it owns local goals). So it is a write to the shared realm,
      and it is refused unless both hold, with nothing written:

      - **the caller may publish to the source realm.** ``realm_sync``'s own publish gate runs
        (``realm_sync.may_publish(source, …)`` with the launcher-brokered ``credential``) and its
        ``RealmSyncError`` propagates: ``sync_auth_failed`` (no credential, or one for another
        realm), ``role_insufficient`` / ``membership_denied``, ``realm_revoked``. Asked FIRST when
        a credential is given, so a member who may not publish is told so before being asked to
        confirm; a call with no credential is asked to confirm first.
      - **the caller named the realm it leaves.** ``confirm_leave_realm`` must be the source
        realm's id or name; absent or naming anything else is ``workspace_move_confirm_required``
        with ``owner_realm_id`` and ``owner_realm_name``.

    * EVERY move out writes the LEAVE into the realm it left (``record_deleted_workspace`` — what
      :func:`remove_workspace` writes: off ``workspace_ids``, onto ``deleted_workspace_ids``, a
      live lift superseded), server-bound or not, so realm sync carries it whenever that realm
      syncs — now or later. A local realm reaches other machines too: through the player's
      personal repo (``sync_manifest_ref`` is set by its first sync, so "does it sync" cannot be
      asked at move time — RT-WORKSPACE-MOVE-OUT-OF-PERSONAL-REPO-REALM), and a realm that turned
      local when the member left its server is bound again by a re-join
      (RT-REJOIN-KEEPS-WORKSPACES-MOVED-WHILE-LOCAL). Without the leave the other machine's copy
      is republished into the source, or the team's copy is written back over the moved one. Only
      the confirm and the publish gate above are a server-bound source's: a local realm is the
      player's own. The pull keeps the moved workspace on this machine (``realm_sync.pull_overwrite``: the
      tombstone applier and the overwrite loop both leave a workspace that names another realm).
      Moving it back lifts the ledger again.

    Publish order (``publish_owed``): the TARGET first when it is server-bound, then the source —
    so the workspace is never absent from both remotes.

    Writes, under the assign lock: the board (:func:`_board_before_a_move`), the workspace's ``realm_id``, every
    source realm's ``workspace_ids`` entry out, then the target's in — so a crash in between leaves
    a state a replay of the same move heals. Last, when the moved workspace is the ACTIVE one and the active realm
    is not the target, the pointer falls to that realm's next workspace (``reconcile_active_workspace_to_realm``).
    """
    from agent_runtime.work import board_moved

    target_id = _clean_id(realm_id)
    workspaces, realms = WorkspaceStore(), RealmStore()
    with workspace_realm_assign_lock():
        workspace = _managed_workspace(workspaces, workspace_id)
        try:
            target = realms.get(target_id)
        except NotFound:
            raise WorkspaceManageRefused(WorkspaceManageReason.REALM_NOT_FOUND) from None
        _require_live_realm(target)
        every = realms.list_all(include_archived=True)
        sources = [item for item in _move_sources([workspace], every)[workspace.id] if item.id != target.id]
        from_realm_id, shared = _check_move_out(
            workspace, sources, target_id=target.id, confirm=confirm_leave_realm,
            credential=credential, membership=membership,
        )
        moved = workspace.realm_id != target.id
        left, let_go = _board_before_a_move(workspace.id, shared, target)
        if moved:
            workspace.realm_id = target.id
            workspace = workspaces.save(workspace)
        board_moved(workspace.id, left, target)
        for source in sources:
            record_deleted_workspace(source, workspace.id)
            realms.save(source)
            moved = True
        target_changed = lift_deleted_workspace(target, workspace.id)
        if workspace.id not in target.workspace_ids:
            target.workspace_ids.append(workspace.id)
            target_changed = True
        if target_changed:
            realms.save(target)
            moved = True
        active_realm_id = realms.active_id()
        if workspaces.active_id() == workspace.id and active_realm_id and active_realm_id != target.id:
            try:
                reconcile_active_workspace_to_realm(realms.get(active_realm_id))
            except NotFound:  # a dangling realm pointer has no realm to reconcile to
                pass
    publish_owed = [realm.id for realm in ([target] if target.server_id else []) + shared] if moved else []
    flags = {"moved": moved, "from_realm_id": from_realm_id, "active_workspace_id": workspaces.active_id(),
             "publish_owed": publish_owed, **let_go}
    return workspace_row(workspace), flags


def _board_before_a_move(workspace_id: str, shared: list[Realm], target: Realm) -> tuple[str | None, dict[str, Any]]:
    """Before the move is written: the workspace's task board and the chats shared in it stop sending to
    the server's realm it leaves, as at a leave (``realm_leave.make_realm_local``), and its slot document is ready for
    the server's realm it goes back to.
    ``(the server it leaves, the answer's two flags)``."""
    from agent_runtime.vocabulary import now_iso
    from agent_runtime.shared_chats import let_go_of_the_realm
    from agent_runtime.work import WorkRefused, restore_left_slot

    left, let_go = next((source.server_id for source in shared if source.server_id != target.server_id), None), None
    try:
        # MUTATION: let go after the save and test_a_move_out_disconnects_the_board's refused move is made.
        if left is not None:
            let_go = let_go_of_the_realm(workspace_id, at=now_iso(), server_id=left, moved=True)
    except WorkRefused as busy:
        raise WorkspaceManageRefused(WorkspaceManageReason.BOARD_BUSY, detail=busy.reason.value) from busy
    if target.server_id:
        restore_left_slot(workspace_id, server_id=target.server_id)
    return left, {"board_disconnected": let_go is not None and let_go.board is not None,
                  "chats_unshared": len(let_go.chats) if let_go else 0}


def _admit_leaving_shared_realms(shared: list, from_realm_id: str | None, confirm: Any, credential: Any,
                                 membership: Any) -> None:
    """The two gates of a move out of server-bound realm(s) — see :func:`move_workspace_realm`."""
    from agent_runtime.realm_membership import may_publish

    def authorize() -> None:
        for source in shared:
            may_publish(source, credential, membership=membership)

    if credential is not None:
        authorize()
    owner = next((source for source in shared if source.id == from_realm_id), shared[0])
    if not _names_realm(confirm, owner):
        raise WorkspaceManageRefused(WorkspaceManageReason.CONFIRM_LEAVE, owner_realm_id=owner.id,
                                     owner_realm_name=str(owner.name or ""))
    if credential is None:
        authorize()
