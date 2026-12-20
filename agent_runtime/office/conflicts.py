"""Sync conflicts on office actors: scan the sidecars (typed outcomes, never a
guessed key passed off as a read one), resolve one, and the write-path guard.

Functions over an ``OfficeStore`` (composition — the class binds each one as a
method, so ``store.<name>(...)`` reads exactly as before).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

from hermes_time import now

import agent_runtime.office.defaults as office_models
from agent_runtime.office.locations import office_conflict_path, office_conflicts_dir
from agent_runtime.vocabulary import SyncConflict
from agent_runtime.store import office_lock
from agent_runtime.vocabulary import OfficeActor
from agent_runtime.office.files import _write_actor
from agent_runtime.office.models import ConflictReviewChanged, ConflictScan, ConflictTeamSide, OfficeActorOutcome
from agent_runtime.office.normalize import _safe_actor_ref
from agent_runtime.vocabulary import from_jsonable, read_json, safe_id, to_jsonable
from agent_runtime.store import archive_conflict_sidecar, guard_no_conflict, park_conflict_sidecar
from agent_runtime.vocabulary import SyncTake
from agent_runtime.office.changes import notify_office_change

if TYPE_CHECKING:
    from agent_runtime.office.store import OfficeStore

__layer__ = "stores"

__all__ = [
    "TakeRemoteSettle",
    "_guard_no_conflict",
    "park_hold",
    "resolve_conflict",
    "retire_hold",
    "scan_conflicts",
]


class TakeRemoteSettle(Protocol):
    """What taking the team's copy of a held desk settles in realm sync, handed in by the caller (realms'
    ``OfficeTakeSettle``): the office sits below realm sync and never imports its verbs."""

    def actor(self, workspace_id: str, actor_key: str, actor: OfficeActor | None) -> object:
        """That ONE desk's baseline entry: the adopted desk's hash, or none for a desk the team removed."""

    def flow_graphs(self, workspace_id: str) -> object:
        """The realm's drawing baselines whose desk left the walk's scope."""


def _review_version(workspace_id: str, key: str, path: Path, payload: dict) -> str | None:
    """Bind the exact hold to its address. Diagnostics never authorize a removal."""
    if (path != office_conflict_path(workspace_id, key)
            or payload.get("actor_key") != key
            or payload.get("workspace_id") != workspace_id
            or "remote_actor" not in payload):
        return None
    remote = payload["remote_actor"]
    if remote is not None and (not isinstance(remote, dict) or not remote.get("actor_key")):
        return None
    # Include the full payload, even when a publisher reuses the advertised hashes.
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def scan_conflicts(store: OfficeStore, workspace_id: str) -> ConflictScan:
    """Every unresolved conflict sidecar, and how each key was ARRIVED at.

    Replaces ``conflict_actor_keys``, which returned the bare list and
    answered a decode failure by substituting ``path.stem`` — silently. The
    filename is a TOKEN (``office_models.actor_file_token``: sanitised,
    truncated at 64 with a hash suffix), so for a long key the substitute is
    not the actor key at all, and ``office resolve-conflict --actor <it>``
    finds nothing. A caller handed a bare list could not tell that entry
    from a real one, and both readers of this — the snapshot's parity
    warning and the CLI's surface row — present these as keys an operator
    can act on.

    The substitution STAYS: a conflict the operator can half-name beats a
    conflict they cannot see. What is gone is the silence. Callers that only
    want the keys spell ``.keys``, which makes dropping the provenance a
    visible choice rather than the default.

    ``*.resolved.json`` sidecars are skipped before any read: they are the
    record of a conflict that was already dealt with, not a conflict.
    """

    conflicts_dir = office_conflicts_dir(workspace_id)
    if not conflicts_dir.exists():
        return ConflictScan([], [], {}, {})
    keys: list[str] = []
    outcomes: list[OfficeActorOutcome] = []
    kinds: dict[str, ConflictTeamSide] = {}
    versions: dict[str, str] = {}
    for path in sorted(conflicts_dir.glob("*.json")):
        if path.name.endswith(".resolved.json"):
            continue
        try:
            payload = read_json(path)
            key = str(payload.get("actor_key") or "").strip()
        except Exception as exc:  # the scan survives one bad file
            outcomes.append(
                OfficeActorOutcome.conflict_key_from_filename(
                    workspace_id, path.stem, exc
                )
            )
            keys.append(path.stem)
            continue
        # An EMPTY ``actor_key`` in a sidecar that decoded fine is the same
        # guess by a different route — the payload was readable and simply
        # did not say — so it is recorded the same way rather than passing
        # for a read key.
        if not key:
            outcomes.append(
                OfficeActorOutcome.conflict_key_from_filename(
                    workspace_id, path.stem, ValueError("actor_key missing")
                )
            )
            keys.append(path.stem)
            continue
        outcomes.append(OfficeActorOutcome.conflict_read(workspace_id, key))
        keys.append(key)
        # MUTATION: drop this line and test_a_held_desk_says_what_the_teammate_did reddens.
        version = _review_version(workspace_id, key, path, payload)
        if version is not None:
            kinds[key] = ConflictTeamSide.of_sidecar(payload)
            versions[key] = version
    return ConflictScan(keys, outcomes, kinds, versions)


def park_hold(
    store: OfficeStore,
    workspace_id: str,
    actor_key: str,
    *,
    kind: str,
    remote_actor: OfficeActor | None,
    local_hash: str | None,
    remote_hash: str | None,
) -> bool:
    """Persist a pull's hold and tell this office's watchers when it lands."""
    with office_lock(workspace_id):
        written = park_conflict_sidecar(
            office_conflict_path(workspace_id, actor_key),
            # A later hold with identical content must reject a retry of this one.
            ids={"workspace_id": workspace_id, "actor_key": actor_key, "hold_id": uuid4().hex},
            kind=kind,
            remote_field="remote_actor",
            remote_body=to_jsonable(remote_actor),
            local_hash=local_hash,
            remote_hash=remote_hash,
        )
        if written:
            notify_office_change(workspace_id)
    return written


def resolve_conflict(
    store: OfficeStore,
    workspace_id: str,
    actor_key: str,
    *,
    take: str,
    review_version: str,
    updated_by: str = "operator",
    correlation_id: str | None = None,
    dry_run: bool = False,
    settle: TakeRemoteSettle,
) -> OfficeActor | None:
    """Resolve a realm-sync conflict sidecar for an actor. ``take=local``
    keeps the local actor; ``take=remote`` adopts the sidecar's remote copy
    (or archives the local actor for an edit-vs-remove tombstone, as the
    pull's archive arm does: no tombstone of this machine's). Both
    ``take="remote"`` arms settle that ONE desk's realm baseline entry
    (the handed-in ``settle``: realms' ``OfficeTakeSettle``), so the team's copy is not
    offered back as an unpublished change. Always archives the sidecar and
    emits ``office.actor.conflict_resolved``.

    Every arm tells the office's subscribers (``notify_office_change``): the
    sidecar's archive moves the office row's ``conflict_actor_keys`` even when
    ``take="local"`` writes no actor row.

    This arm writes a peer's row into the live directory like
    :meth:`adopt_remote_actor`, but it is an operator gesture whose whole
    content is the decision to adopt the peer's copy as local truth, where a
    pull is automatic (the D3 ruling at :meth:`adopt_remote_actor`).
    Neither arm runs a write-path fence."""

    try:
        take = SyncTake(str(take or "").strip().lower())
    except ValueError:
        raise ValueError("invalid_request") from None
    wsid = safe_id(workspace_id)
    if not wsid:
        raise ValueError("invalid_request")
    with office_lock(wsid):
        sidecar_path = office_conflict_path(wsid, actor_key)
        if not sidecar_path.exists():
            raise SyncConflict(f"no_conflict:{actor_key}")
        try:
            sidecar = read_json(sidecar_path)
        except (OSError, ValueError) as exc:
            raise ConflictReviewChanged(None) from exc
        current = _review_version(wsid, actor_key, sidecar_path, sidecar) if isinstance(sidecar, dict) else None
        if current is None or review_version != current:
            raise ConflictReviewChanged(current)
        result_actor: OfficeActor | None = None
        if take is SyncTake.LOCAL:
            if store.actor_exists(wsid, actor_key):
                result_actor = store.get_actor(wsid, actor_key)
        else:  # take == remote
            remote = sidecar.get("remote_actor")
            if isinstance(remote, dict):
                actor = from_jsonable(OfficeActor, remote)
                actor.workspace_id = wsid
                actor.state = "active"
                actor.revision = max(int(actor.revision or 1), 1) + 1
                actor.updated_at = now()
                actor.updated_by = _safe_actor_ref(updated_by)
                result_actor = actor
                if not dry_run:
                    _write_actor(actor)
                    # The desk the team's copy gave back: its subscribers re-read the office.
                    notify_office_change(wsid)
                    # The team's copy is what this desk now holds, so its baseline says so — that ONE entry
                    # (RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-HELD-DESK-LEAVES-UNPUBLISHED-CHANGES).
                    # MUTATION: drop this call and
                    # test_taking_the_teams_edit_of_a_held_desk_leaves_nothing_to_publish reddens.
                    settle.actor(wsid, actor.actor_key, actor)
            elif store.actor_exists(wsid, actor_key):
                # Remote removed the actor (edit-vs-remove) → archive local.
                _take_remote_removal(store, wsid, actor_key, updated_by=updated_by,
                                     correlation_id=correlation_id, dry_run=dry_run, settle=settle)
        if dry_run:
            # take value + sidecar existence validated; return the would-be
            # resolved actor in memory. Leave the sidecar in place and emit
            # nothing (matches the real return, incl. None for edit-vs-remove).
            return result_actor
        _archive_actor_conflict_sidecar(wsid, actor_key)
        # The conflict ledger moved on ALL THREE arms: the subscribers re-read the office.
        notify_office_change(wsid)
        store._emit(
            "office.actor.conflict_resolved",
            correlation_id,
            workspace_id=wsid,
            actor_key=actor_key,
            take=take.value,
            revision=getattr(result_actor, "revision", None),
        )
    return result_actor


def _take_remote_removal(store: OfficeStore, wsid: str, actor_key: str, *, updated_by: str,
                         correlation_id: str | None, dry_run: bool, settle: TakeRemoteSettle) -> None:
    """``take=remote`` on an edit-vs-remove hold, under the held ``office_lock``: the team removed the
    desk, so the local one is archived as the pull's archive arm would (nothing on a dry run)."""

    actor = store.get_actor(wsid, actor_key)
    if dry_run:
        return
    # Locked variant — see remove_actor: office_lock is not
    # reentrant.
    surface = store._ensure_surface_locked(
        wsid, created_by=updated_by
    )
    # The pull's own archive arm, rule for rule (``office_sync._reconcile_actors``): the REALM
    # removed this desk, so no tombstone of this machine's (one minted here grew the surface's
    # ledger, an "office layout changed" nobody made), and the baseline entry leaves with the
    # row. MUTATIONS: record the tombstone again, or drop the settle, and
    # test_taking_the_teams_delete_of_a_held_desk_leaves_nothing_to_publish reddens.
    store._archive_actor_locked(
        surface,
        actor,
        reason="remote_removed",
        updated_by=updated_by,
        emit=False,
        correlation_id=correlation_id,
        record_tombstone=False,
    )
    settle.actor(wsid, actor_key, None)
    # The desk left this realm's shipped desks, so its drawing left the walk's scope with it.
    # MUTATION: drop this call and
    # test_taking_the_teams_delete_of_a_desk_leaves_its_drawing_unpublished_too reddens.
    settle.flow_graphs(wsid)


def retire_hold(store: OfficeStore, workspace_id: str, actor_key: str) -> bool:
    """Retire a held desk's sidecar because a later PULL found the key is no longer a conflict (only one side
    changed, both converged, or the team's copy is back at the baseline). The pull that creates a hold is the one
    owner of retiring it (RT-REALM-HELD-DESK-THE-TEAM-PUT-BACK-STILL-SAYS-DELETED, review w1118a.40 D17): a
    sidecar left behind said the team had deleted a desk it had put back, and Take theirs archived that desk.

    Archived to ``.resolved.json`` like a resolve's, and the conflict ledger row goes to live clients the same
    way, so the sync strip's pill clears. Returns whether there was a hold to retire.
    """

    wsid = safe_id(workspace_id)
    if not wsid or not office_conflict_path(wsid, actor_key).exists():
        return False
    with office_lock(wsid):
        if not office_conflict_path(wsid, actor_key).exists():
            return False
        _archive_actor_conflict_sidecar(wsid, actor_key)
        notify_office_change(wsid)
    return True


def _guard_no_conflict(store: OfficeStore, workspace_id: str, actor_key: str) -> None:
    guard_no_conflict(office_conflict_path(workspace_id, actor_key), f"actor_conflict:{actor_key}")


def _archive_actor_conflict_sidecar(workspace_id: str, actor_key: str) -> None:
    """Move an actor's resolved sidecar to ``<actor token>.resolved.json``."""
    archive_conflict_sidecar(
        office_conflict_path(workspace_id, actor_key),
        office_conflicts_dir(workspace_id) / f"{office_models.actor_file_token(actor_key)}.resolved.json",
        {"actor_key": actor_key},
    )
