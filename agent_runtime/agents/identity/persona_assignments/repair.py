"""Roster repairs: steering edges that name a non-instance token or a missing
instance, and chat bindings whose session no longer exists in the session DB.

Functions taking the ``PersonaInstanceStore`` writer as their first argument.
"""

from __future__ import annotations

from contextlib import ExitStack

from typing import TYPE_CHECKING, Any

from agent_runtime.vocabulary import looks_like_persona_instance_id
from agent_runtime.agents.identity.persona_assignments.chat_binding import clear_chat_session_binding
from agent_runtime.agents.identity.persona_assignments.scan import _session_presence_probe, PersonaScanRefusal
from agent_runtime.agents.identity.persona_assignments.steering import _commit_steer
from agent_runtime.agents.identity.persona_assignments.vocabulary import _BINDING_REPAIR_REASON
from agent_runtime.vocabulary import safe_assignment_text

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "repair_missing_chat_session_bindings",
    "repair_missing_steering_references",
    "repair_non_instance_steering",
]


def repair_non_instance_steering(
    store: PersonaInstanceStore,
    persona_instance_id: str | None = None,
    *,
    apply: bool = True,
) -> dict[str, Any]:
    """Strip non-instance principals out of the steering set (evented, dry-run aware).

    The steering-parent SET (``steered_by``) may hold ONLY persona-instance ids. A legacy
    mint seeded the operator principal into it (``steered_by=["operator"]``), which the HUD
    then rendered as a phantom "steered by operator" edge. ``steered_by`` keeps only its
    instance-shaped parents; ``spawned_by`` is provenance and is never touched.

    Everything else on the row (mode, goal, session) is untouched — this is a
    steering repair, not a detach. Honors dry-run: with ``apply=False``
    nothing is written and no event is emitted (the on-disk row stays
    byte-identical); with ``apply=True`` each repaired row goes through the
    single steer write path (``_commit_steer`` → one
    ``persona_instance.steered`` event + state patch).
    ``persona_instance_id`` targets one row; ``None`` scans every row.
    """
    targets = (
        [store.get(persona_instance_id)]
        if persona_instance_id
        else store.list_all()
    )
    repairs: list[dict[str, Any]] = []
    for instance in targets:
        steered_before = list(instance.steered_by)
        kept = [p for p in steered_before if looks_like_persona_instance_id(p)]
        bogus_steered = [p for p in steered_before if not looks_like_persona_instance_id(p)]
        if not bogus_steered:
            continue
        updates: dict[str, Any] = {"steered_by": kept}
        record = {
            "persona_instance_id": instance.id,
            "steered_by_before": steered_before,
            "steered_by_after": kept,
            "removed_steered_by": bogus_steered,
        }
        repairs.append(record)
        if not apply:
            continue
        _commit_steer(
            store,
            instance,
            updates,
            added=[],
            removed=bogus_steered,
            detached=not kept,
        )
    return {
        "applied": bool(apply),
        "dry_run": not apply,
        "repaired": repairs,
        "repaired_count": len(repairs),
    }


def repair_missing_steering_references(
    store: PersonaInstanceStore,
    *,
    apply: bool = True,
) -> dict[str, Any]:
    """Remove steering parents that no longer resolve to a live instance.

    JSON shape validation cannot catch a syntactically valid id whose row
    has been retired or reaped. This is the referential-integrity repair:
    it preserves every live parent and all child context (``spawned_by`` is
    provenance and stays), and emits the ordinary steering event when
    applied. Dry-run is side-effect free.

    REFUSES, whole, when any instance row will not decode. ``live_ids`` is
    this repair's entire notion of what exists, and it is derived by
    SUBTRACTION: a parent id absent from it is stripped from its child as
    dangling. An unreadable row is absent from it for a reason that has
    nothing to do with the parent being gone — so under the short list every
    child edge naming that row is destroyed, and the strip is a delete-shaped
    write minted out of a parse error. There is no partial answer available
    here the way there is for a per-workspace office publish: one unreadable
    row poisons the membership question for EVERY child at once, because the
    set is what the predicate tests against. So the refusal is the whole
    sweep, it writes nothing, and it says how many rows it could not read.
    """
    scan = store.scan_all()
    refusal = PersonaScanRefusal.for_scan("persona_instances", scan.unreadable)
    if refusal is not None:
        return {
            "applied": False,
            "dry_run": not apply,
            "refused": refusal.as_dict(),
            "repaired": [],
            "repaired_count": 0,
        }
    instances = scan.instances
    live_ids = {instance.id for instance in instances}
    repairs: list[dict[str, Any]] = []
    for instance in instances:
        before = list(instance.steered_by)
        kept = [parent for parent in before if parent in live_ids]
        missing = [parent for parent in before if parent not in live_ids]
        if not missing:
            continue
        repairs.append(
            {
                "persona_instance_id": instance.id,
                "steered_by_before": before,
                "steered_by_after": kept,
                "missing_parent_ids": sorted(set(missing)),
            }
        )
        if not apply:
            continue
        _commit_steer(
            store,
            instance,
            {"steered_by": kept},
            added=[],
            removed=missing,
            detached=not kept,
        )
    return {
        "applied": bool(apply),
        "dry_run": not apply,
        # Additive and uniform across both arms, so a consumer reads one
        # shape: ``None`` is the positive statement "the whole store was
        # readable", never the absence of an answer.
        "refused": None,
        "repaired": repairs,
        "repaired_count": len(repairs),
    }


def repair_missing_chat_session_bindings(
    store: PersonaInstanceStore,
    *,
    apply: bool = True,
    session_db: Any | None = None,
) -> dict[str, Any]:
    """Clear chat-session bindings whose session SessionDB no longer has.

    A persona instance can outlive its chat: the operator deletes the
    conversation through a path that does not own the instance store (the
    generic ``hermes sessions delete``, a gateway/web delete, a scrub), and
    the pointer is left dangling. The snapshot's persona-chat projection is
    READ-ONLY, so it can only hide the row and account a ``session_not_in_db``
    drop — one permanent parity anomaly per orphan, forever. This is the
    write-path repair that retires them.

    Fail-safe by construction:

    * a binding is cleared ONLY on a positive "absent" answer from a
      positively-enumerating SessionDB; an unavailable, unreadable or empty
      database repairs nothing at all (see :func:`_session_presence_probe`),
      because a blind read must never reap a live pointer;
    * an instance with a live worker/run binding is held;
    * ``apply=False`` is a pure report: no writes, no events.
    """

    with ExitStack() as readers:
        probe, skip_reason = _session_presence_probe(readers, session_db)
        if probe is None:
            return {
                "applied": False,
                "dry_run": not apply,
                "skipped": skip_reason,
                "repaired": [],
                "repaired_count": 0,
                "held": [],
                "held_count": 0,
            }

        repairs: list[dict[str, Any]] = []
        held: list[dict[str, Any]] = []
        for instance in store.list_all():
            # An empty pointer is the absence of a binding, not a session id to probe; dry-run and apply
            # read the same candidate set.
            pointers = {pointer for pointer in (safe_assignment_text(instance.default_chat_session_id, limit=200),)
                        if pointer}
            if not pointers:
                continue
            missing = sorted(session_id for session_id in pointers if probe(session_id) == "absent")
            if not missing:
                continue
            if store.turn_in_flight(instance):
                held.extend(
                    {
                        "persona_instance_id": instance.id,
                        "persona_id": instance.persona_id,
                        "session_id": session_id,
                        "reason": "active-binding",
                    }
                    for session_id in missing
                )
                continue
            for session_id in missing:
                if not apply:
                    repairs.append(
                        {
                            "persona_instance_id": instance.id,
                            "persona_id": instance.persona_id,
                            "session_id": session_id,
                            "cleared_fields": ["default_chat_session_id"],
                            "reason": _BINDING_REPAIR_REASON,
                        }
                    )
                    continue
                record = clear_chat_session_binding(
                    store,
                    instance,
                    session_id=session_id,
                    reason=_BINDING_REPAIR_REASON,
                )
                if record is not None:
                    repairs.append(record)
        return {
            "applied": bool(apply),
            "dry_run": not apply,
            "repaired": repairs,
            "repaired_count": len(repairs),
            "held": held,
            "held_count": len(held),
        }

