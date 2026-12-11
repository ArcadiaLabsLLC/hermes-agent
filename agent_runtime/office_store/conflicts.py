"""Sync conflicts on office actors: scan the sidecars (typed outcomes, never a
guessed key passed off as a read one), resolve one, and the write-path guard.

Functions over an ``OfficeStore`` (composition — the class binds each one as a
method, so ``store.<name>(...)`` reads exactly as before).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from hermes_time import now

from agent_runtime import office_models
from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import SyncConflict
from agent_runtime.store import office_lock
from agent_runtime.vocabulary import OfficeActor
from agent_runtime.office_store.files import _write_actor
from agent_runtime.office_store.models import ConflictScan, ConflictTeamSide, OfficeActorOutcome
from agent_runtime.office_store.normalize import _safe_actor_ref
from agent_runtime.vocabulary import from_jsonable, read_json, safe_id
from agent_runtime.store_conflicts import archive_conflict_sidecar, guard_no_conflict
from agent_runtime.sync_take import SyncTake

if TYPE_CHECKING:
    from agent_runtime.office_store.store import OfficeStore

__layer__ = "stores"

__all__ = [
    "_guard_no_conflict",
    "resolve_conflict",
    "retire_hold",
    "scan_conflicts",
]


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

    conflicts_dir = paths.office_conflicts_dir(workspace_id)
    if not conflicts_dir.exists():
        return ConflictScan([], [])
    keys: list[str] = []
    outcomes: list[OfficeActorOutcome] = []
    kinds: dict[str, ConflictTeamSide] = {}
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
        kinds[key] = ConflictTeamSide.of_sidecar(payload)
    return ConflictScan(keys, outcomes, kinds)


def resolve_conflict(
    store: OfficeStore,
    workspace_id: str,
    actor_key: str,
    *,
    take: str,
    updated_by: str = "operator",
    allow_class_key: bool = False,
    correlation_id: str | None = None,
    dry_run: bool = False,
) -> OfficeActor | None:
    """Resolve a realm-sync conflict sidecar for an actor. ``take=local``
    keeps the local actor; ``take=remote`` adopts the sidecar's remote copy
    (or archives the local actor for an edit-vs-remove tombstone, as the
    pull's archive arm does: no tombstone of this machine's). Both
    ``take="remote"`` arms settle that ONE desk's realm baseline entry
    (``realm_sync.settle.settle_office_actor``), so the team's copy is not
    offered back as an unpublished change. Always archives the sidecar and
    emits ``office.actor.conflict_resolved``.

    BOTH ``take="remote"`` arms also emit their ``office_actor`` patch — the
    adopt arm an ``upsert``, the edit-vs-remove arm the ``remove``
    ``_archive_actor_locked`` has always emitted. ``take="local"`` writes no
    row and emits none.

    Those actor rows were never the missing half. The resolution also
    ARCHIVES the conflict sidecar, which takes the key out of the office
    row's ``conflict_actor_keys``, and no ``office_actor`` patch carries that
    field (the launcher's ``_applyOfficeActorPatch`` never writes it) — so a
    covered batch would clear the desk and leave the sync strip's conflict
    pill lit for the rest of the session. **That is what
    :meth:`_emit_conflict_resolved_patch` now carries**, on all three arms,
    which is why the archive is the thing it pairs with rather than the
    write: ``take="local"`` moves the ledger and nothing else. The domain
    event is coverable from 2026-09-04 (w12/l3), gated on the client
    declaring ``office_conflict``. See ``patch_coverage`` for the ruling in
    full.

    ``allow_class_key`` is the operator's on-the-record override for the
    class-key fence below (``harness office resolve-conflict
    --allow-class-key``); see ``_guard_class_keyed_adoption``.

    Why this arm IS fenced when :meth:`adopt_remote_actor` is not, given
    that both write a peer's row into the live directory of the same
    workspace: the discriminator every fence in this store keys on is LOCAL
    AUTHORING INTENT, not the row's provenance. A pull is automatic — no
    operator, no consent to offer, and nobody to take an override — so
    fencing it would only mean refusing to hold what a peer published (the
    D3 ruling at :meth:`adopt_remote_actor`). ``resolve-conflict --take
    remote`` is the opposite case in every respect: it is an operator
    gesture whose whole content is the decision to adopt the peer's copy as
    local truth, it has an override to hand them (``allow_class_key``), and
    the refusal it can raise points at a real next move. Same input class,
    opposite dispositions, one rule."""

    try:
        take = SyncTake(str(take or "").strip().lower())
    except ValueError:
        raise ValueError("invalid_request") from None
    wsid = safe_id(workspace_id)
    if not wsid:
        raise ValueError("invalid_request")
    # Deferred: ``office_sync`` imports this package.
    from agent_runtime.realm_sync.settle import settle_office_actor

    with office_lock(wsid):
        sidecar_path = paths.office_conflict_path(wsid, actor_key)
        if not sidecar_path.exists():
            raise SyncConflict(f"no_conflict:{actor_key}")
        sidecar = read_json(sidecar_path)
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
                store._guard_class_keyed_adoption(wsid, actor, allow_class_key=allow_class_key)
                actor.revision = max(int(actor.revision or 1), 1) + 1
                actor.updated_at = now()
                actor.updated_by = _safe_actor_ref(updated_by)
                result_actor = actor
                if not dry_run:
                    # ABSENCE asked under the lock that is already held for
                    # the write — the same question ``upsert_actor`` asks,
                    # and the only one the fold's insert-on-absent cares
                    # about. A resolve CAN land on an absent row: the
                    # conflict sidecar outlives an archive of its own key.
                    created = not store.actor_exists(wsid, actor.actor_key)
                    _write_actor(actor)
                    # The half this arm was missing. Its sibling one branch
                    # down archives through ``_archive_actor_locked``, which
                    # emits its remove patch even with the domain event
                    # suppressed — so a resolve that TOOK a desk away
                    # reached every live consumer and a resolve that GAVE
                    # you one reached none. Exactly the H1 asymmetry
                    # ``adopt_remote_actor`` closed for the pull lane, on
                    # the same lane, one method up. Inside the lock and
                    # before the domain event, like every other emitter in
                    # this class — see ``_emit_actor_patch``.
                    store._emit_actor_patch(
                        actor, created=created, correlation_id=correlation_id
                    )
                    # The team's copy is what this desk now holds, so its baseline says so — that ONE entry
                    # (RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-HELD-DESK-LEAVES-UNPUBLISHED-CHANGES).
                    # MUTATION: drop this call and
                    # test_taking_the_teams_edit_of_a_held_desk_leaves_nothing_to_publish reddens.
                    settle_office_actor(wsid, actor.actor_key, actor)
            elif store.actor_exists(wsid, actor_key):
                # Remote removed the actor (edit-vs-remove) → archive local.
                _take_remote_removal(store, wsid, actor_key, updated_by=updated_by,
                                     correlation_id=correlation_id, dry_run=dry_run)
        if dry_run:
            # take value + sidecar existence validated; return the would-be
            # resolved actor in memory. Leave the sidecar in place and emit
            # nothing (matches the real return, incl. None for edit-vs-remove).
            return result_actor
        _archive_actor_conflict_sidecar(wsid, actor_key)
        # The row the archive above moves, on ALL THREE arms — the fact that
        # kept this method's domain event uncoverable. Before the domain
        # event and inside the lock, like every emitter in this class.
        store._emit_conflict_resolved_patch(
            wsid, actor_key, correlation_id=correlation_id
        )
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
                         correlation_id: str | None, dry_run: bool) -> None:
    """``take=remote`` on an edit-vs-remove hold, under the held ``office_lock``: the team removed the
    desk, so the local one is archived as the pull's archive arm would (nothing on a dry run)."""

    # Deferred: ``office_sync`` imports this package.
    from agent_runtime.realm_sync.settle import settle_flow_graph_scope_for_workspace, settle_office_actor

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
    settle_office_actor(wsid, actor_key, None)
    # The desk left this realm's shipped desks, so its drawing left the walk's scope with it.
    # MUTATION: drop this call and
    # test_taking_the_teams_delete_of_a_desk_leaves_its_drawing_unpublished_too reddens.
    settle_flow_graph_scope_for_workspace(wsid)


def retire_hold(store: OfficeStore, workspace_id: str, actor_key: str) -> bool:
    """Retire a held desk's sidecar because a later PULL found the key is no longer a conflict (only one side
    changed, both converged, or the team's copy is back at the baseline). The pull that creates a hold is the one
    owner of retiring it (RT-REALM-HELD-DESK-THE-TEAM-PUT-BACK-STILL-SAYS-DELETED, review w1118a.40 D17): a
    sidecar left behind said the team had deleted a desk it had put back, and Take theirs archived that desk.

    Archived to ``.resolved.json`` like a resolve's, and the conflict ledger row goes to live clients the same
    way, so the sync strip's pill clears. Returns whether there was a hold to retire.
    """

    wsid = safe_id(workspace_id)
    if not wsid or not paths.office_conflict_path(wsid, actor_key).exists():
        return False
    with office_lock(wsid):
        if not paths.office_conflict_path(wsid, actor_key).exists():
            return False
        _archive_actor_conflict_sidecar(wsid, actor_key)
        store._emit_conflict_resolved_patch(wsid, actor_key)
    return True


def _guard_no_conflict(store: OfficeStore, workspace_id: str, actor_key: str) -> None:
    guard_no_conflict(paths.office_conflict_path(workspace_id, actor_key), f"actor_conflict:{actor_key}")


def _archive_actor_conflict_sidecar(workspace_id: str, actor_key: str) -> None:
    """Move an actor's resolved sidecar to ``<actor token>.resolved.json``."""
    archive_conflict_sidecar(
        paths.office_conflict_path(workspace_id, actor_key),
        paths.office_conflicts_dir(workspace_id) / f"{office_models.actor_file_token(actor_key)}.resolved.json",
        {"actor_key": actor_key},
    )
