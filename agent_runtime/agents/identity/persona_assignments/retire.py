"""The retire verb: instance end-of-life. Refuse a working agent, move its row into a
fresh ``*_retire`` batch, event it, take its office actors off the canvas and persist
the receipt. The archive layout, the receipt, the office half and the retired-id set
are their own modules beside this one (``retire_archive``, ``retire_receipt``,
``retire_office``, ``retired_ids``).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from agent_runtime.agents.identity.persona_assignments.errors import PersonaInstanceRetireError
from agent_runtime.agents.identity.persona_assignments.retire_archive import (
    RETIRED, _archive_instance_row, _retire_archive_batches, new_retire_batch_dir, REPLICA_RETIRE_BATCH_SUFFIX)
from agent_runtime.agents.identity.persona_assignments.retire_office import _archive_office_placements
from agent_runtime.agents.identity.persona_assignments.retire_receipt import _write_retire_receipt, retire_receipt_path
from agent_runtime.agents.identity.persona_assignments.retired_ids import retired_instance_row
from agent_runtime.agents.identity.actor_words import named_actor, removal_activity
from agent_runtime.store import RING_SCHEDULES, ring
from agent_runtime.vocabulary import PersonaInstance, safe_assignment_text, safe_assignment_token

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = ["finish_cut_retires", "retire"]


def retire(
    store: PersonaInstanceStore,
    persona_instance_id: str,
    *,
    reason: str = "placement removed",
    requested_by: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Instance end-of-life: archive a placement-backed (or otherwise
    deliberate) persona-instance ROW and emit an EventLog event.

    The operator ruling is that a deliberate placement IS the instance:
    deleting the placement ends the instance's life. This is the sanctioned
    verb for that transition — the row file MOVES to
    ``persona_instances_archive/<ts>_retire/`` (archive-never-delete), an
    evented mutation (no silent row move). Chat sessions and turn stores
    stay untouched on disk (history is never destroyed); the projection
    simply stops listing the row because ``list_all`` only globs the live
    dir, so every instance-fed surface (snapshot, roster, chat history,
    flow node dropdown) drops it on the next frame.

    The returned dict carries the OFFICE half beside the row's own fields:
    ``archived_actor_keys`` (every actor this retire took off the level) and
    ``office_archive_failures`` (every one it could not, with its error).
    Both are ADDITIVE and neither is authoritative over the row archive —
    the office projection may be unavailable and the retirement still
    stands — but they are no longer DISCARDED, which is what let a
    half-state (row archived, desk still on the canvas) exist with nothing
    able to detect it. ``agent_retire.perform_agent_retire`` is the service
    that puts them on an operator ack (placement plan D7).

    They are also PERSISTED, beside the tombstone, so a client that lost the
    ack can still be told what the office half did
    (``retire_receipt._write_retire_receipt``, H-H5). ``retire_receipt_path`` says
    where — ``None``, with ``retire_receipt_error`` beside it, when nothing
    could be written.

    Refuses with a typed :class:`PersonaInstanceRetireError` (never a silent
    no-op) when a live run/worker still resolves (``instance_active`` — never
    archive a working agent). Any instance retires: there is no hidden copy to
    guard (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT; the archive is what
    keeps an archived ``personainst_<persona>`` archived, now that nothing mints it). The two
    ASSIGNMENT guards this method used to carry left with AX2; the class
    docstring above carries the argument."""
    try:
        instance = store.get(persona_instance_id)
    except Exception as exc:
        raise PersonaInstanceRetireError(
            "not_found",
            f"persona instance not found: {persona_instance_id}",
            persona_instance_id=safe_assignment_token(persona_instance_id) or str(persona_instance_id),
        ) from exc

    if store.turn_in_flight(instance):
        raise PersonaInstanceRetireError(
            "instance_active",
            f"{instance.id} has a turn in flight; never retire a working agent",
            persona_instance_id=instance.id,
        )

    archive_dir = new_retire_batch_dir()
    archived_path = _archive_instance_row(store, instance, archive_dir)
    if archived_path is None:
        raise PersonaInstanceRetireError(
            "not_found",
            f"persona instance row is not on disk: {instance.id}",
            persona_instance_id=instance.id,
        )
    safe_reason = safe_assignment_text(reason, limit=240) or "placement removed"
    # Never null (RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT, review w1118a.53 D9): a retire
    # nobody named an actor for records ``unknown``, and the record says so in words.
    normalized_requested_by = named_actor(requested_by)
    activity = removal_activity(
        normalized_requested_by, agent_name=instance.display_name, workspace_id=instance.workspace_id, store=store
    )
    payload: dict[str, Any] = {
        "reason": safe_reason,
        "persona_id": instance.persona_id,
        "mode": instance.mode,
        "archive_dir": str(archive_dir),
        "requested_by": normalized_requested_by,
        "activity": activity,
    }
    store.event("persona_instance.retired", instance, payload)
    # Prune-lane hook (mirrors close_for_task / the janitor): a retired
    # instance must not leave a phantom office desk. Best-effort; office
    # archival never fails the retire.
    #
    # The gesture's token rides INTO the office half (S8b). Before it, a
    # removal gesture's two verbs lived in two correlation spaces: the
    # create/office writes stamped `correlation_id` on their events and
    # the retire's office removes stamped nothing, so one grep over the two
    # logs could not join the halves of a single operator action — the
    # exact defect EG-2.3 built the token to retire.
    office = _archive_office_placements(
        store, instance, correlation_id=correlation_id, requested_by=normalized_requested_by
    )
    result = {
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "display_name": instance.display_name,
        "mode": instance.mode,
        "reason": safe_reason,
        "requested_by": normalized_requested_by,
        "activity": activity,
        "archive_path": str(archived_path),
        "archive_dir": str(archive_dir),
        # The office half, ADDITIVE and never authoritative over the row
        # archive above it: which actors this retire took off the canvas, and
        # which it could not. Empty failures is the claim "every bound actor
        # archived" — a claim this method could not make while the prune's
        # outcome was discarded (plan D7).
        "archived_actor_keys": list(office.get("archived_actor_keys") or []),
        "office_archive_failures": list(office.get("failures") or []),
    }
    return {**result, **_record_and_tell(store, instance, archive_dir, result)}


def _record_and_tell(
    store: PersonaInstanceStore, instance: PersonaInstance, archive_dir: Path, result: dict[str, Any]
) -> dict[str, Any]:
    """Write the retire's receipt, then tell the lists, in that order: whoever hears the notice asks who did it, and
    the receipt is the answer. Returns the receipt's fields of the ack."""

    receipt = _write_retire_receipt(store, archive_dir, result)
    # MUTATION: drop this and test_an_agent_added_renamed_placed_or_retired_pushes_one_agents_notice reddens.
    store.listing_changed(instance.id, instance.workspace_id, change=RETIRED)
    ring(RING_SCHEDULES)  # those of its chats pause
    return receipt


def finish_cut_retires(store: PersonaInstanceStore) -> list[str]:
    """Finish each retire a stopped process left between its row and its receipt: the agent was gone, and its actor
    stayed on the map for good. Returns the instance ids whose retire it finished. Each start runs this, so only the
    batches newer than the last whole one can hold one, and the archive's other batches are not read.

    Who asked is not written: the receipt never was, and ``removal_actor`` says nobody was recorded."""

    finished: list[str] = []
    for batch in _retire_archive_batches():
        if batch.name.endswith(REPLICA_RETIRE_BATCH_SUFFIX):
            continue  # a realm's removal writes no receipt
        cut = [row.stem for row in batch.glob("*.json") if not retire_receipt_path(batch, row.stem).exists()]
        if not cut:
            break
        for instance_id in cut:
            instance = retired_instance_row(store, instance_id)
            if instance is None:
                continue
            # MUTATION: write the receipt alone and test_a_retire_cut_short_is_finished_at_the_next_start keeps the actor.
            office = _archive_office_placements(store, instance)
            _write_retire_receipt(store, batch, {
                "persona_instance_id": instance.id,
                "persona_id": instance.persona_id,
                "display_name": instance.display_name,
                "mode": instance.mode,
                "archived_actor_keys": list(office.get("archived_actor_keys") or []),
                "office_archive_failures": list(office.get("failures") or []),
            })
            finished.append(instance.id)
    return finished
