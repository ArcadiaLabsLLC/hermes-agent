"""The realm-sync replication door onto the roster: mint or refresh a replicated
instance from a peer's row (only the travel allowlist crosses), retire a
replica, and apply a peer's steering edges (cycle-validated like a local edit).

Functions taking the ``PersonaInstanceStore`` writer as their first argument.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hermes_time import now

from agent_runtime.install_roots import roots
from agent_runtime.agents import (
    CharacterAssignmentReplication,
    PersonaInstanceRetireError,
    REALM_SYNC_ACTOR,
    REPLICA_RETIRE_BATCH_SUFFIX,
    RETIRED,
    _archive_instance_row,
    _validate_no_steering_cycle,
    ensure_persisted_personas,
    persona_instance_path,
    persona_instances_archive_dir,
    persona_instances_dir,
    removal_activity,
)
from agent_runtime.realm_families.kept_here import FOLDER_KEYS, name_portrait, names_here, note_folders
from agent_runtime.realm_families.other_realms import keep_other_realms_skills
from agent_runtime.realm_families.persona_instance_sync.projection import project_persona_instance
from agent_runtime.vocabulary import (
    PersonaInstance,
    _coerce_travel_value,
    _MISSING_TRAVEL_FIELD,
    _role_for_persona_or_template,
    dedupe_tokens,
    safe_assignment_text,
)

if TYPE_CHECKING:
    from agent_runtime.realm_families.belongs import RealmsOwn
    from agent_runtime.agents import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "_replica_row",
    "apply_replicated_steering",
    "park_replica",
    "replicate_instance",
    "retire_replica",
    "unpark_replica",
]


def replicate_instance(
    store: PersonaInstanceStore,
    body: dict[str, Any],
    *,
    realm_id: str,
    adopt_existing: PersonaInstance | None = None,
    settings_travel: bool = False,
) -> PersonaInstance:
    """THE door a realm pull writes a replicated agent through.

    A replication mint is a **THIRD intent class** (plan §3.5). It is not
    AUTHORED — no operator clicked on this machine, so it must not produce
    the receipts an authored create produces — and it is not DIAGNOSTIC — it
    is not a repair of a local projection against a local truth, but the
    arrival of a peer's authored fact. So it gets its own verb here and its
    own event type (``persona_instance.replicated``), rather than reusing
    ``_mint_instance``: ``persona_instance.created`` means "this machine
    authored an agent" to every consumer that reads it, and one pull would
    otherwise look like N creates in the log an operator greps.

    Why a STORE DOOR and not a raw ``persona_instances/`` write in the
    applier. Three facts are store-level and all three would be lost:

    * the DELTA PATCH. This is the one place not to repeat a mistake made
      one lane over three days ago — ``apply_board_pull`` writes cards with
      raw atomic writes, so a pull that GIVES you a card reaches no live
      consumer while one that ARCHIVES a card emits (open queue row). A
      replicated instance that needs an app restart to appear has not been
      replicated as far as the operator is concerned.
    * the §1.3 DERIVATIONS. ``role`` / ``runtime_root`` /
      ``state`` / the durable chat root are this machine's answers, and an
      applier deriving them would be a second authority over what a
      persona-instance row means.

    ``adopt_existing`` is the ADOPT arm: the row is already here and only
    the travelling surface moves. Every §1.2 field on it is preserved
    BY CONSTRUCTION — the arm copies the existing record and writes only
    allowlisted keys onto it — so this door cannot express "adopt a live
    binding" even by mistake.

    ``settings_travel`` False (a realm's body): the agent's model stays this computer's, and the slots it works in
    are taken only where that puts it in no other folder of this person; otherwise they wait
    (``kept_here.note_folders``). True: the same person's own copy of the agent, taken whole.

    No tombstone is minted here, ever: nothing is being deleted. No office
    write happens here either — the desk arrived through its own lane, and
    writing it again would be a second authority over one row.
    """

    from agent_runtime.realm_kit import PERSONA_INSTANCE_MODEL_KEYS, PERSONA_INSTANCE_TRAVEL_FIELDS

    travels = PERSONA_INSTANCE_TRAVEL_FIELDS | PERSONA_INSTANCE_MODEL_KEYS if settings_travel else PERSONA_INSTANCE_TRAVEL_FIELDS
    body = name_portrait(body, names_here(realm_id))
    instance_id = str(body["id"])
    persona_id = str(body["persona_id"])
    created = adopt_existing is None
    if adopt_existing is not None:
        instance = replace(adopt_existing)
    else:
        instance = _replica_row(store, instance_id, persona_id, body)

    before = replace(instance)
    _take_surface(instance, body, travels, realm_id)
    if not settings_travel:
        _keep_folders(before, instance)
    instance.updated_at = now()

    existing_character = adopt_existing.character_assignment if adopt_existing is not None else None
    instance = store.write(instance, character_change=CharacterAssignmentReplication(
        expected_record=existing_character,
        incoming_record=body.get("character_assignment", existing_character),
        travel_fields=travels,
    ))
    if not settings_travel:
        note_folders(realm_id, instance_id, body, project_persona_instance(instance))
    # ``source``/``realm_id`` on the payload: the ``updated_by="realm_sync"``
    # precedent, so an operator reading the log can tell a peer's arrival
    # from their own click without joining against anything.
    store.event(
        "persona_instance.replicated",
        instance,
        {
            "source": "realm_sync",
            "realm_id": str(realm_id),
            "action": "replicated" if created else "adopted",
        },
    )
    return instance


def _take_surface(instance: PersonaInstance, body: dict[str, Any], travels: frozenset[str], realm_id: str) -> None:
    """The travelling SURFACE of ``body``, wholesale. A key the publisher cleared clears
    here too — a locally stale override that outlived the upstream write
    removing it is the same clobber class the record split exists to end.

    ``steered_by`` is deliberately NOT applied here: the edges are phase
    two (plan §3.4), because an edge may name a parent this pass has not
    minted yet. ``character_assignment`` is CharacterAssignmentReplication's: it compares
    against the local row under the write lock, which is empty for a brand-new replica.
    """

    from agent_runtime.realm_kit import cleared_travel_value

    for name in sorted(travels - {"id", "persona_id", "steered_by", "character_assignment"}):
        value = body.get(name, _MISSING_TRAVEL_FIELD)
        if value is _MISSING_TRAVEL_FIELD:
            value = cleared_travel_value(name)
        if name == "skill_overrides":
            value = keep_other_realms_skills(value, instance.skill_overrides, realm_id)
        setattr(instance, name, _coerce_travel_value(name, value))


def _folders_of(instance: PersonaInstance) -> tuple[set[Path], Path | None]:
    """The folders of this computer the agent's slots are bound to, and the one it works in."""

    from agent_runtime.workspaces import bound_path, resolve_primary

    bound = {name: bound_path(name, workspace_id=instance.workspace_id) for name in instance.assigned_slots or ()}
    return {path for path in bound.values() if path}, bound.get(resolve_primary(instance)[0])


def _keep_folders(before: PersonaInstance, after: PersonaInstance) -> None:
    """``after`` with the slots it had, or none, where its new ones are another folder of this person's."""

    held, worked_in = _folders_of(before)

    def moves() -> bool:
        folders, works_in = _folders_of(after)
        return not folders <= held or works_in not in (None, worked_in)

    # MUTATION: answer at once and test_a_pull_puts_no_agent_in_another_folder reddens.
    if moves():
        for name in FOLDER_KEYS:
            setattr(after, name, getattr(before, name))
    if moves():
        after.assigned_slots, after.primary_slot, after.slot_context_files = [], None, {}


def _replica_row(store: PersonaInstanceStore, instance_id: str, persona_id: str, body: dict[str, Any]) -> PersonaInstance:
    """A brand-new replica's LOCAL half — plan §1.3, derived, never carried.

    ``role`` comes from the persona definition that
    arrived in the SAME pull (the applier runs after
    ``apply_persona_config_pull`` for exactly this reason); travelling them
    would let a stale copy shadow the definition beside it. It has no chat: a pull
    knows no person, and a chat made here was nobody's, so it was in no account's
    list. Whoever writes to the agent first makes its first chat, as their own.
    """

    return PersonaInstance(
        id=instance_id,
        persona_id=persona_id,
        role=str(_role_for_persona_or_template(persona_id, ensure_persisted_personas) or ""),
        display_name=safe_assignment_text(body.get("display_name"), limit=120),
        runtime_root=str(roots.store_root()),
        updated_at=now(),
    )


def retire_replica(
    store: PersonaInstanceStore,
    persona_instance_id: str,
    *,
    reason: str = "remote_removed",
    realm_id: str | None = None,
) -> dict[str, Any]:
    """Archive a replicated row when its DESK left — plan §5.2, nothing else.

    Two things this deliberately does NOT do, and both are the point:

    * **It runs no office half.** :meth:`retire` calls
      ``_archive_office_placements``, which archives through
      ``remove_actor``'s DEFAULT ``record_tombstone=True`` — a realm-visible
      ledger entry. Here the authored tombstone already exists upstream, and
      the pull's own office lane has already archived the local desk that
      triggered this, so minting a second one is the duplicate-authority
      defect §5.2 forbids. That is what "``record_tombstone=False``
      semantics" MEANS for this family: a persona-instance row has no
      realm-visible ledger of its own, so withholding the office write is
      the whole of it.
    * **It mints no tombstone of any kind.** Nothing in the replication lane
      ever does. The row MOVES to the archive (archive-never-delete) and the
      projection stops listing it, exactly as :meth:`retire` does.

    Refuses typed — never silently — on the guard :meth:`retire` carries: a
    LIVE run binding.
    A working agent is never archived; the pull accounts it as held and
    re-decides next pass, the "keep the baseline, retry" repair
    ``_reconcile_actors`` already uses one lane over.
    """

    instance = store.get(persona_instance_id)
    if store.turn_in_flight(instance):
        raise PersonaInstanceRetireError(
            "instance_active",
            f"{instance.id} has a turn in flight; never archive a working agent",
            persona_instance_id=instance.id,
        )

    archive_dir = (
        persona_instances_archive_dir()
        / f"{now().strftime('%Y%m%dT%H%M%SZ')}{REPLICA_RETIRE_BATCH_SUFFIX}"
    )
    archived_path = _archive_instance_row(store, instance, archive_dir)
    if archived_path is None:
        raise PersonaInstanceRetireError(
            "not_found",
            f"persona instance row is not on disk: {instance.id}",
            persona_instance_id=instance.id,
        )
    payload: dict[str, Any] = {
        "reason": safe_assignment_text(reason, limit=240) or "remote_removed",
        "persona_id": instance.persona_id,
        "mode": instance.mode,
        "archive_dir": str(archive_dir),
        "source": "realm_sync",
        # A removal synced from the realm: the realm is who removed it here, never null
        # (RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT).
        "requested_by": REALM_SYNC_ACTOR,
        "activity": removal_activity(
            REALM_SYNC_ACTOR, agent_name=instance.display_name, workspace_id=instance.workspace_id, store=store
        ),
    }
    if realm_id:
        payload["realm_id"] = str(realm_id)
    store.event("persona_instance.retired", instance, payload)
    # A revert is the act of the person who pressed it, not the realm's: nobody is told who removed the agent.
    store.listing_changed(instance.id, instance.workspace_id, change=RETIRED if reason == "remote_removed" else None)
    return {
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "archive_path": str(archived_path),
        "archive_dir": str(archive_dir),
    }


def park_replica(store: PersonaInstanceStore, persona_instance_id: str, parked_dir: Path) -> PersonaInstance:
    """Move a live row whole into ``parked_dir`` (a realm re-key parks the team's agents there; never a retire,
    whose archive would stop a re-join's pull bringing the agent back). Refuses
    ``instance_active``, as :func:`retire_replica` does, while a turn of it is in flight."""

    instance = store.get(persona_instance_id)
    if store.turn_in_flight(instance):
        raise PersonaInstanceRetireError(
            "instance_active",
            f"{instance.id} has a turn in flight; never park a working agent",
            persona_instance_id=instance.id,
        )
    live = persona_instance_path(persona_instance_id)
    parked_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(live), str(parked_dir / live.name))
    return instance


def unpark_replica(store: PersonaInstanceStore, parked_path: Path) -> PersonaInstance:
    """Move a parked row back into the live folder and return it."""

    from agent_runtime.agents import decode_stored_instance

    live = persona_instances_dir() / parked_path.name
    live.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(parked_path), str(live))
    instance = decode_stored_instance(json.loads(live.read_text(encoding="utf-8")))
    return instance


def apply_replicated_steering(
    store: PersonaInstanceStore, persona_instance_id: str, parents: list[str], *, realm_id: str, own: RealmsOwn | None = None
) -> tuple[list[str], list[dict[str, str]]]:
    """Phase TWO of the mint (plan §3.4): the authored steering edges.

    Returns ``(applied, dropped)``. An edge whose target is still absent
    after phase one is DROPPED with a typed row, never silently — the target
    may be a row this realm never published, or one whose own admission was
    refused. ``_validate_no_steering_cycle`` runs per edge, so a hostile or
    corrupt remote graph cannot install a cycle even though every edge in it
    passed the content door. ``own`` (a pull's): an edge to an agent this computer holds outside the realm is one whose
    target is absent.
    """

    applied: list[str] = []
    dropped: list[dict[str, str]] = []
    for parent in dedupe_tokens(parents):
        if parent == persona_instance_id:
            dropped.append({"parent": parent, "reason": "self_edge"})
            continue
        # MUTATION: leave ``own`` out and test_a_placed_agent_is_one_of_the_realms reddens.
        if not persona_instance_path(parent).exists() or (own is not None and own.seat(parent) is not None):
            dropped.append({"parent": parent, "reason": "parent_absent"})
            continue
        try:
            _validate_no_steering_cycle(store, persona_instance_id, parent)
        except Exception as exc:  # accounted, never silent
            dropped.append({"parent": parent, "reason": type(exc).__name__})
            continue
        applied.append(parent)
    try:
        instance = store.get(persona_instance_id)
    except Exception as exc:  # the row went away under us
        dropped.append({"parent": "", "reason": type(exc).__name__})
        return [], dropped
    if list(instance.steered_by) == applied:
        return applied, dropped
    instance.steered_by = applied
    instance.updated_at = now()
    store.write(instance)
    store.event(
        "persona_instance.replicated",
        instance,
        {
            "source": "realm_sync",
            "realm_id": str(realm_id),
            "action": "steered",
            "steered_by": list(applied),
        },
    )
    return applied, dropped
