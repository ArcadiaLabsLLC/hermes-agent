"""The store writes one decided realm revert makes, and the hash it realigns to.

``realm_revert_families`` decides (``classify_revert``) and ``realm_revert_decision``
accounts (``RevertRow``); this module performs the write each decision names — restore,
adopt, archive-local — through each family's own store door (the skill family's door is its realm skills
folder, written back from a commit), and reads back the content hash the
baseline is realigned to. Every function raises; ``realm_revert._revert_one``
turns a raise into a ``refused_store_error`` row, so nothing here reports.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any

from agent_runtime.office import defaults as office_models
from agent_runtime.board import defaults as board_models
from agent_runtime.board import board_archived_card_path
from agent_runtime.office import office_archived_actor_path
from agent_runtime.realms.sync.realm_sync import (
    StoreDriftItem,
)
from agent_runtime.realms.sync.realm_sync.families import SyncFamily

__layer__ = "lanes"

#: ``updated_by`` on every write this lane takes. The pull's arms stamp
#: ``realm_sync``; this one says which sync lane moved the row, so an operator
#: reading an actor's provenance can tell a peer's pull from their own revert.
REVERT_ACTOR_REF = "realm_sync_revert"


def _refuse_flow_graph(body):
    """The canvas family's admission door — ``parse_flow_graph_doc``, and only it.

    A ``Refusal`` in the shared shape so the row reads like every other family's,
    carrying the parser's own code. Nothing else is added: this is the exact door
    ``apply_flow_graph_pull`` holds, and a revert must write nothing a pull could
    not have written — nor refuse what a pull would have admitted.
    """

    from agent_runtime.board import FlowGraphDocError, parse_flow_graph_doc
    from agent_runtime.realms.sync.flow_graph_sync import REFUSAL_INVALID_REMOTE_DOCUMENT
    from agent_runtime.realms.sync.sync_admission import Refusal

    graph_id = str((body or {}).get("graph_id") or "") if isinstance(body, dict) else ""
    try:
        parse_flow_graph_doc(body)
    except FlowGraphDocError as exc:
        return Refusal(graph_id, REFUSAL_INVALID_REMOTE_DOCUMENT, str(exc))
    return None


def _adopt_flow_graph(item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None) -> None:
    # ``set_doc`` is the pull's own arm, so the document is validated by
    # ``parse_flow_graph_doc`` on the way in and never written raw.
    # ``requested_by`` says which lane moved it, the way ``REVERT_ACTOR_REF``
    # does for the stores that take an ``updated_by``.
    from agent_runtime.board import FlowGraphStore, parse_flow_graph_doc

    FlowGraphStore().set_doc(parse_flow_graph_doc(entity), requested_by=REVERT_ACTOR_REF)


def _adopt_persona_instance(
    item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None
) -> None:
    # Through the SAME store door the pull writes replicas with, so a revert
    # writes nothing a pull could not have written — including the delta
    # patch and the ``persona_instance.replicated`` receipt. ``entity`` here
    # is the projected BODY (a dict), not a record: this family's upstream
    # artifact is one document for the whole realm.
    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    try:
        existing = store.get(item.item_key)
    except Exception:
        existing = None
    store.replicate_instance(entity, realm_id=str(realm_id or ""), adopt_existing=existing)
    # The realm's steering too, through the pull's phase-two door, and any dropped edge recorded
    # in the pull's ledger, so the baseline below is the one the next pull agrees with.
    from agent_runtime.realms.sync.persona_instance_sync.pull import settle_reverted_instance

    settle_reverted_instance(str(realm_id or ""), store, item.item_key, entity)


def _adopt_office_actor(item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None) -> None:
    entity.workspace_id = item.container
    entity.state = "active"
    office_store.adopt_remote_actor(entity, updated_by=REVERT_ACTOR_REF)


def _adopt_office_surface(item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None) -> None:
    entity.workspace_id = item.container
    office_store.adopt_remote_surface(entity, updated_by=REVERT_ACTOR_REF)


def _adopt_board(item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None) -> None:
    entity.board_id = item.container
    board_store.adopt_remote_board(entity, updated_by=REVERT_ACTOR_REF)


#: Each family's adopt arm; a family not named here is a board card (``_adopt_from_upstream``'s own body).
_ADOPT_ARMS = MappingProxyType({
    SyncFamily.FLOW_GRAPH: _adopt_flow_graph,
    SyncFamily.PERSONA_INSTANCE: _adopt_persona_instance,
    SyncFamily.OFFICE_ACTOR: _adopt_office_actor,
    SyncFamily.OFFICE_SURFACE: _adopt_office_surface,
    SyncFamily.BOARD: _adopt_board,
})


def _adopt_from_upstream(
    item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None = None
) -> None:
    """Write the subtree artifact over the local row — the pull's adopt arms,
    unchanged.

    "Unchanged" is the whole contract of this function, and it is why the board
    families moved when their pull arm did. They went through
    ``atomic_json_write`` for as long as ``board_sync.apply_board_pull`` did —
    the office store grew evented ``adopt_remote_*`` verbs in the actor-lifecycle
    wave (H1) and the board store did not, so this lane matched its family's pull
    arm rather than inventing a third spelling. The board store now has
    ``adopt_remote_board`` / ``adopt_remote_card`` and the pull routes through
    them, so this lane does too: four families, four store doors, and a revert
    that still writes nothing a pull could not have written.
    """

    arm = _ADOPT_ARMS.get(item.family)
    if arm is not None:
        arm(item, entity, office_store=office_store, board_store=board_store, realm_id=realm_id)
        return
    entity.state = "active"
    board_store.adopt_remote_card(
        entity, board_id=item.container, updated_by=REVERT_ACTOR_REF
    )


def _restore_office_actor(
    item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None
) -> None:
    if office_archived_actor_path(item.container, item.item_key).exists():
        restored = office_store.restore_actor(
            item.container, item.item_key, updated_by=REVERT_ACTOR_REF
        )
        if office_models.office_content_hash(restored) == office_models.office_content_hash(entity):
            return
    _adopt_from_upstream(item, entity, office_store=office_store, board_store=board_store)


#: Each family's restore arm; a family not named here is a board card (``_restore_from_upstream``'s own body).
#: The canvas has no un-archive verb, and for a stronger reason than the instance family's:
#: ``FlowGraphStore.archive`` MOVES the file into ``flow_graphs_stale/`` and leaves no ledger entry behind,
#: so there is no resurrection guard to clear and "restore" and "adopt" are the same write. The stale copy
#: stays where archive-never-delete put it — a second copy of a drawing the projection can rebuild is not
#: worth a second verb, and the operator's own last local bytes are exactly what ``flow_graphs_stale/`` is for.
#: A replicated AGENT has no un-archive verb of its own and does not need one: the store door mints a row
#: for an id with no live file, deriving this machine's §1.3 half exactly as the pull would. So "restore"
#: and "adopt" are the same write for that family too, and its archived copy stays on disk.
_RESTORE_ARMS = MappingProxyType({
    SyncFamily.FLOW_GRAPH: _adopt_from_upstream,
    SyncFamily.PERSONA_INSTANCE: _adopt_from_upstream,
    SyncFamily.OFFICE_ACTOR: _restore_office_actor,
})


def _restore_from_upstream(
    item: StoreDriftItem, entity, *, office_store, board_store, realm_id: str | None = None
) -> None:
    """The un-archive door, then the upstream content on top of it.

    Two writes and not one, deliberately. The archive copy holds THIS machine's
    last local bytes, and only the store's own restore verb clears the
    resurrection-guard ledger entry that made the row invisible; adopting the
    upstream copy straight over a live-but-tombstoned key would leave a desk
    that the next pull's classifier still reads as archived. When the restored
    content already equals upstream's, the second write is skipped — the
    idempotence this lane promises is not paid for with a revision bump per
    call.

    A key that is in the resurrection-guard ledger with NO archive copy behind
    it falls through to the adopt arm alone, which leaves the ledger entry
    standing. No writer in this runtime produces that state (the archive copy is
    written BEFORE the ledger entry, and ``remove_actor`` itself reports
    not-found in it), so it is not machinery this lane grows a second door for —
    but it is why the ledger check is spelled as "is there an archive copy" and
    not "is this key archived".
    """

    arm = _RESTORE_ARMS.get(item.family)
    if arm is not None:
        arm(item, entity, office_store=office_store, board_store=board_store, realm_id=realm_id)
        return
    if board_archived_card_path(item.container, item.item_key).exists():
        restored = board_store.restore_card(
            item.item_key, board_id=item.container, updated_by=REVERT_ACTOR_REF
        )
        if board_models.board_content_hash(restored) == board_models.board_content_hash(entity):
            return
    _adopt_from_upstream(item, entity, office_store=office_store, board_store=board_store)


def _archive_flow_graph(item: StoreDriftItem, *, office_store, board_store) -> None:
    # A drawing the realm does not have. ``archive`` MOVES it into
    # ``flow_graphs_stale/`` — the same door owner-liveness reaping uses —
    # so archive-never-delete holds and the operator's map is recoverable by
    # hand. ``record_tombstone=False`` is structural here rather than a
    # parameter: a graph carries no realm-visible ledger at all, so there is
    # nowhere for this lane to mint one.
    from agent_runtime.board import FlowGraphStore

    store = FlowGraphStore()
    store.archive(item.item_key, store.stale_dir())


def _archive_persona_instance(item: StoreDriftItem, *, office_store, board_store) -> None:
    # A locally-authored agent the realm does not have. The instance record
    # carries NO realm-visible ledger at all, so ``record_tombstone=False``
    # is structural here rather than a parameter: ``retire_replica`` archives
    # the row and deliberately runs no office half, which is the only place
    # this lane could have minted a ledger entry.
    from agent_runtime.agents import PersonaInstanceStore

    PersonaInstanceStore().retire_replica(item.item_key, reason="revert_local_only")


def _archive_office_actor(item: StoreDriftItem, *, office_store, board_store) -> None:
    office_store.remove_actor(
        item.container,
        item.item_key,
        reason="revert_local_only",
        updated_by=REVERT_ACTOR_REF,
        record_tombstone=False,
    )


#: Each family's archive-local arm; a family not named here is a board card (``_archive_local_only``'s own body).
_ARCHIVE_ARMS = MappingProxyType({
    SyncFamily.FLOW_GRAPH: _archive_flow_graph,
    SyncFamily.PERSONA_INSTANCE: _archive_persona_instance,
    SyncFamily.OFFICE_ACTOR: _archive_office_actor,
})


def _archive_local_only(item: StoreDriftItem, *, office_store, board_store) -> None:
    """THE ruling, spelled once: a revert archives through the
    ``record_tombstone=False`` lane on both stores, so no realm-visible ledger
    entry is minted. See the module docstring (§AX7)."""

    arm = _ARCHIVE_ARMS.get(item.family)
    if arm is not None:
        arm(item, office_store=office_store, board_store=board_store)
        return
    board_store.archive_card(
        item.item_key,
        board_id=item.container,
        reason="revert_local_only",
        updated_by=REVERT_ACTOR_REF,
        record_tombstone=False,
    )


def _actions():
    """``realm_revert_decision.RevertAction``."""

    from agent_runtime.realms.revert.realm_revert_decision import RevertAction

    return RevertAction


def _apply_persona_def(item: StoreDriftItem, entity, action, **_stores: Any) -> None:
    # ONE arm: RESTORE never arises (the family has no ``removed`` rows)
    # and ARCHIVE_LOCAL is refused by the table, so this is the adopt —
    # the pull's own door, which writes the record through
    # ``AgentStore.save`` and never deletes a persona.
    from agent_runtime.realms.sync.persona_config_pull import adopt_persona_def

    adopt_persona_def(item.item_key, entity)


def _apply_skill(
    item: StoreDriftItem, entity, action, *, realm_id: str | None, **_stores: Any
) -> None:
    # ONE write for every action: the skill's folder in the realm's skills folder becomes what the upstream
    # commit holds (``realm_revert_decision.SkillAtCommit``) — RESTORE and ADOPT alike. ARCHIVE_LOCAL is a skill
    # folder that commit never held (``entity`` None): its untracked files are removed, as git's clean would.
    from agent_runtime.realms.sync.realm_sync.git_plumbing import restore_folder_from_commit
    from agent_runtime.realms.sync.realm_sync.sync_repo import realm_skills_dir

    if entity is not None:
        restore_folder_from_commit(entity.repo, entity.sha, entity.rel)
        return
    import shutil

    from agent_runtime.store import RealmStore

    folder = realm_skills_dir(RealmStore().get(str(realm_id))).joinpath(*item.item_key.split("/"))
    if folder.is_dir():
        shutil.rmtree(folder)


def _apply_store_row(
    item: StoreDriftItem, entity, action, *, office_store, board_store, realm_id: str | None
) -> None:
    """The office, board, instance and canvas rows: the pull lane's own write arms."""

    if action is _actions().RESTORE:
        _restore_from_upstream(
            item, entity, office_store=office_store, board_store=board_store, realm_id=realm_id
        )
    elif action is _actions().ADOPT:
        _adopt_from_upstream(
            item, entity, office_store=office_store, board_store=board_store, realm_id=realm_id
        )
    else:  # ARCHIVE_LOCAL
        _archive_local_only(item, office_store=office_store, board_store=board_store)


def _hash_persona_definition(item: StoreDriftItem, *, office_store, board_store) -> str:
    from agent_runtime.realms.sync.persona_config_projection import local_persona_bodies, persona_def_hash

    # What a publish would now ship for this persona — the same body the
    # drift walk hashes, so a reverted row reads ``local == baseline``.
    return persona_def_hash(local_persona_bodies([item.item_key])[item.item_key])


def _hash_flow_graph(item: StoreDriftItem, *, office_store, board_store) -> str:
    from agent_runtime.board import FlowGraphStore
    from agent_runtime.realms.sync.flow_graph_sync import flow_graph_def_hash, project_flow_graph

    return flow_graph_def_hash(
        project_flow_graph(FlowGraphStore().get(item.item_key), dropped=[])
    )


def _hash_persona_instance(item: StoreDriftItem, *, office_store, board_store) -> str:
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.realms.sync.persona_instance_sync import persona_instance_def_hash, project_persona_instance

    return persona_instance_def_hash(
        project_persona_instance(PersonaInstanceStore().get(item.item_key))
    )


def _hash_office_actor(item: StoreDriftItem, *, office_store, board_store) -> str:
    return office_models.office_content_hash(office_store.get_actor(item.container, item.item_key))


def _hash_office_surface(item: StoreDriftItem, *, office_store, board_store) -> str:
    return office_models.office_content_hash(office_store.get_surface(item.container))


def _hash_board(item: StoreDriftItem, *, office_store, board_store) -> str:
    return board_models.board_content_hash(board_store.get(item.container))


#: Each family's post-write content hash; a family not named here is a board card
#: (``_current_content_hash``'s own body).
_HASH_ARMS = MappingProxyType({
    SyncFamily.PERSONA_DEFINITION: _hash_persona_definition,
    SyncFamily.FLOW_GRAPH: _hash_flow_graph,
    SyncFamily.PERSONA_INSTANCE: _hash_persona_instance,
    SyncFamily.OFFICE_ACTOR: _hash_office_actor,
    SyncFamily.OFFICE_SURFACE: _hash_office_surface,
    SyncFamily.BOARD: _hash_board,
})


def _current_content_hash(item: StoreDriftItem, *, office_store, board_store) -> str:
    """The baseline is realigned from the STORE's post-write content, not from
    the upstream artifact's hash.

    The two are not always equal and the difference is the honest part:
    ``adopt_remote_surface`` UNIONS the resurrection-guard ledger (C1), so a
    surface holding a local-only tombstone the realm has not seen re-hashes
    away from upstream. Recording the store's own content says "this is what I
    would publish", which is what a baseline means; recording the remote's would
    make the sheet read in-sync for content this install does not hold.
    """

    arm = _HASH_ARMS.get(item.family)
    if arm is not None:
        return arm(item, office_store=office_store, board_store=board_store)
    return board_models.board_content_hash(board_store.get_card(item.item_key, board_id=item.container))


def instance_baseline_after_revert(item: Any, realm_id: str | None) -> str:
    """The instance arm's baseline after a revert wrote the realm's body: the REALM's hash when the replica
    is exactly what the pull's door minted from it (an absent steering parent dropped,
    ``persona_instance_sync.pull.body_as_pulled``), else the replica's own hash as before.

    Realigning to the edge-less hash made the next pull read "local unchanged, realm moved", take the body
    again and reset the baseline: the owner's loop (RT-REALM-PULL-SHOWS-AN-UNTOUCHED-AGENT-AS-CHANGED).
    MUTATION: answer ``local`` alone and
    test_a_real_edit_reverted_leaves_the_baseline_the_next_pull_agrees_with reddens."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.realms.sync.persona_instance_sync import (
        persona_instance_def_hash,
        project_persona_instance,
        read_dropped_steering_ledger,
    )
    from agent_runtime.realms.sync.persona_instance_sync.pull import body_as_pulled
    from agent_runtime.realms.sync.persona_instance_sync.sidecars import instance_baseline_key

    body = project_persona_instance(PersonaInstanceStore().get(item.item_key))
    local = persona_instance_def_hash(body)
    if not realm_id:
        return local
    ledger = read_dropped_steering_ledger(realm_id)
    entry = ledger.get(item.item_key) or {}
    # ``body_as_pulled`` reads the baseline the revert is about to replace; ask it as the pull settled it.
    settled = {instance_baseline_key(item.item_key): str(entry.get("remote_hash") or "")}
    pulled = body_as_pulled(ledger, settled, item.item_key, body)
    return persona_instance_def_hash(pulled) if pulled is not None else local
