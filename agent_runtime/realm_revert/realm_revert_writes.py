"""The store writes one decided realm revert makes, and the hash it realigns to.

``realm_revert_families`` decides (``classify_revert``) and ``realm_revert_decision``
accounts (``RevertRow``); this module performs the write each decision names — restore,
adopt, archive-local — through each family's own store door (the skill family's door is its realm skills
folder, written back from a commit), and reads back the content hash the
baseline is realigned to. Every function raises; ``realm_revert._revert_one``
turns a raise into a ``refused_store_error`` row, so nothing here reports.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.office import defaults as office_models
from agent_runtime.office import office_archived_actor_path
from agent_runtime.realm_sync import StoreDriftItem
from agent_runtime.realm_kit import SyncFamily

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

    from agent_runtime.flow_charts import FlowGraphDocError, parse_flow_graph_doc
    from agent_runtime.realm_families import REFUSAL_INVALID_REMOTE_DOCUMENT
    from agent_runtime.realm_kit import Refusal

    graph_id = str((body or {}).get("graph_id") or "") if isinstance(body, dict) else ""
    try:
        parse_flow_graph_doc(body)
    except FlowGraphDocError as exc:
        return Refusal(graph_id, REFUSAL_INVALID_REMOTE_DOCUMENT, str(exc))
    return None


def _actions():
    """``realm_revert_decision.RevertAction``."""

    from agent_runtime.realm_revert.realm_revert_decision import RevertAction

    return RevertAction


# Each family's ``apply`` arm is the pull lane's own write: a revert writes nothing a pull could not have written.
# The canvas and a replicated agent have no un-archive verb, so RESTORE and ADOPT are the same write for both:
# ``FlowGraphStore.archive`` MOVES the file into ``flow_graphs_stale/`` and leaves no ledger entry, and the agent's
# store door mints a row for an id with no live file. An ARCHIVE_LOCAL arm archives through the
# ``record_tombstone=False`` lane, so no realm-visible ledger entry is minted (§AX7).


def _apply_flow_graph(item: StoreDriftItem, entity, action, **_stores: Any) -> None:
    from agent_runtime.flow_charts import FlowGraphStore, parse_flow_graph_doc

    store = FlowGraphStore()
    if action is _actions().ARCHIVE_LOCAL:
        store.archive(item.item_key, store.stale_dir())  # recoverable by hand from ``flow_graphs_stale/``
        return
    # ``set_doc`` validates through ``parse_flow_graph_doc``; ``requested_by`` says which lane moved it.
    store.set_doc(parse_flow_graph_doc(entity), requested_by=REVERT_ACTOR_REF)


def _apply_persona_instance(item: StoreDriftItem, entity, action, *, realm_id: str | None, **_stores: Any) -> None:
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.realm_families import replicate_instance, retire_replica, settle_reverted_instance

    store = PersonaInstanceStore()
    if action is _actions().ARCHIVE_LOCAL:
        # ``retire_replica`` archives the row and runs no office half, so no ledger entry is minted.
        retire_replica(store, item.item_key, reason="revert_local_only")
        return
    from agent_runtime.realm_families import RealmsOwn

    if (code := RealmsOwn(str(realm_id or "")).seat_body(item.item_key, entity)) is not None:
        raise ValueError(code)
    # ``entity`` is the projected BODY: this family's upstream artifact is one document for the whole realm.
    try:
        existing = store.get(item.item_key)
    except Exception:
        existing = None
    replicate_instance(store, entity, realm_id=str(realm_id or ""), adopt_existing=existing)
    # The realm's steering too, through the pull's phase-two door, and any dropped edge recorded in the pull's
    # ledger, so the baseline is the one the next pull agrees with.
    settle_reverted_instance(str(realm_id or ""), store, item.item_key, entity)


def _apply_office_actor(item: StoreDriftItem, entity, action, *, office_store, **_stores: Any) -> None:
    """RESTORE is two writes, deliberately: the archive copy holds THIS machine's last local bytes, and only the
    store's own restore verb clears the resurrection-guard ledger entry that made the row invisible; adopting
    over a live-but-tombstoned key would leave a desk the next pull still reads as archived. When the restored
    content already equals upstream's, the second write is skipped. A ledger entry with no archive copy (no
    writer produces it) falls through to the adopt alone, hence "is there an archive copy", not "is it archived"."""

    if action is _actions().ARCHIVE_LOCAL:
        office_store.remove_actor(item.container, item.item_key, reason="revert_local_only",
                                  updated_by=REVERT_ACTOR_REF, record_tombstone=False)
        return
    if action is _actions().RESTORE and office_archived_actor_path(item.container, item.item_key).exists():
        restored = office_store.restore_actor(item.container, item.item_key, updated_by=REVERT_ACTOR_REF)
        if office_models.office_content_hash(restored) == office_models.office_content_hash(entity):
            return
    entity.workspace_id = item.container
    entity.state = "active"
    office_store.adopt_remote_actor(entity, updated_by=REVERT_ACTOR_REF)


def _apply_office_surface(item: StoreDriftItem, entity, action, *, office_store, **_stores: Any) -> None:
    # Only ADOPT arises: a surface is never removed or local-only.
    entity.workspace_id = item.container
    office_store.adopt_remote_surface(entity, updated_by=REVERT_ACTOR_REF)


def _apply_persona_def(item: StoreDriftItem, entity, action, *, realm_id: str | None, **_stores: Any) -> None:
    # ONE arm: RESTORE never arises (the family has no ``removed`` rows)
    # and ARCHIVE_LOCAL is refused by the table, so this is the adopt —
    # the pull's own door, which writes the record through
    # ``AgentStore.save`` and never deletes a persona.
    from agent_runtime.realm_families import adopt_persona_def

    adopt_persona_def(item.item_key, entity, realm_id=str(realm_id or ""), settings_travel=False)


def _apply_skill(
    item: StoreDriftItem, entity, action, *, realm_id: str | None, **_stores: Any
) -> str | None:
    # ONE write for every action: the skill's folder in the realm's skills folder becomes what the upstream
    # commit holds (``realm_revert_decision.SkillAtCommit``) — RESTORE and ADOPT alike. ARCHIVE_LOCAL is a skill
    # folder that commit never held (``entity`` None): it moves to the shared skills folder's archive, as a deleted
    # skill does.
    from agent_runtime.realm_git import restore_folder_from_commit
    from agent_runtime.realm_git import realm_skills_dir

    if entity is not None:
        from agent_runtime.realm_git import skill_folder_content
        from agent_runtime.realm_kit import note_person_saved

        restore_folder_from_commit(entity.repo, entity.sha, entity.rel)
        # An older version is the person's change; the last one is none.
        note_person_saved(str(realm_id), item.item_key, skill_folder_content(entity.repo.joinpath(*entity.rel.split("/"))))
        return None
    from agent_runtime.skills import keep_skill
    from agent_runtime.store import RealmStore

    folder = realm_skills_dir(RealmStore().get(str(realm_id))).joinpath(*item.item_key.split("/"))
    # MUTATION: remove the folder instead and
    # test_a_skill_that_was_never_published_is_kept_when_it_is_reverted reddens.
    return keep_skill(folder, item.item_key) if folder.is_dir() else None


# Each family's ``content_hash`` arm: the baseline is realigned from the STORE's post-write content, not from the
# upstream artifact's hash. ``adopt_remote_surface`` UNIONS the resurrection-guard ledger (C1), so a surface
# holding a local-only tombstone the realm has not seen re-hashes away from upstream; the store's own content is
# what this install would publish, which is what a baseline means.


def _hash_persona_definition(item: StoreDriftItem, *, realm_id: str | None, **_stores: Any) -> str:
    from agent_runtime.realm_families import local_persona_bodies, persona_def_hash

    # What a publish would now ship for this persona — the same body the
    # drift walk hashes, so a reverted row reads ``local == baseline``.
    return persona_def_hash(local_persona_bodies([item.item_key], realm_id=realm_id)[item.item_key])


def _hash_flow_graph(item: StoreDriftItem, **_stores: Any) -> str:
    from agent_runtime.flow_charts import FlowGraphStore
    from agent_runtime.realm_families import flow_graph_def_hash, project_flow_graph

    return flow_graph_def_hash(project_flow_graph(FlowGraphStore().get(item.item_key), dropped=[]))


def _hash_office_actor(item: StoreDriftItem, *, office_store, **_stores: Any) -> str:
    return office_models.office_content_hash(office_store.get_actor(item.container, item.item_key))


def _hash_office_surface(item: StoreDriftItem, *, office_store, **_stores: Any) -> str:
    return office_models.office_content_hash(office_store.get_surface(item.container))


def instance_baseline_after_revert(item: Any, *, realm_id: str | None, **_stores: Any) -> str:
    """The instance arm's baseline after a revert wrote the realm's body: the REALM's hash when the replica
    is exactly what the pull's door minted from it (an absent steering parent dropped,
    ``persona_instance_sync.pull.body_as_pulled``), else the replica's own hash as before.

    Realigning to the edge-less hash made the next pull read "local unchanged, realm moved", take the body
    again and reset the baseline: the owner's loop (RT-REALM-PULL-SHOWS-AN-UNTOUCHED-AGENT-AS-CHANGED).
    MUTATION: answer ``local`` alone and
    test_a_real_edit_reverted_leaves_the_baseline_the_next_pull_agrees_with reddens."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.realm_families import (
        persona_instance_def_hash,
        project_persona_instance,
        read_dropped_steering_ledger,
    )
    from agent_runtime.realm_families import body_as_pulled
    from agent_runtime.realm_families import instance_baseline_key

    body = project_persona_instance(PersonaInstanceStore().get(item.item_key), realm_id=realm_id)
    local = persona_instance_def_hash(body)
    if not realm_id:
        return local
    ledger = read_dropped_steering_ledger(realm_id)
    entry = ledger.get(item.item_key) or {}
    # ``body_as_pulled`` reads the baseline the revert is about to replace; ask it as the pull settled it.
    settled = {instance_baseline_key(item.item_key): str(entry.get("remote_hash") or "")}
    pulled = body_as_pulled(ledger, settled, item.item_key, body)
    return persona_instance_def_hash(pulled) if pulled is not None else local
