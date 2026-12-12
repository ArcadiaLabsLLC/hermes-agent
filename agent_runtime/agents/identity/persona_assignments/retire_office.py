"""The office half of a retire: archive every office actor placed for the retiring
instance, best-effort, and return what happened (placement plan D7).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from agent_runtime.vocabulary import PersonaInstance

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = ["_archive_office_placements"]


def _archive_office_placements(
    store: PersonaInstanceStore,
    instance: PersonaInstance,
    *,
    correlation_id: str | None = None,
    requested_by: str | None = None,
) -> dict[str, Any]:
    """Archive office actors when a live placement is retired, and SAY what happened.

    The office half stays best-effort — placement retirement is
    authoritative with or without the office projection, and a retire that
    raised because a desk file was locked would leave the operator unable to
    retire at all — but "best-effort" used to also mean "unsaid": this method
    returned ``None`` and swallowed every fault, so the two-lane removal the
    launcher performs (retire the row, remove the actor) had no receipt
    joining its halves and a half-state (row archived, desk still on the
    canvas) was invisible to everyone including the caller that caused it.
    Placement plan D7: the outcome LEAVES, and ``retire.retire`` puts it on the
    ack.

    Shape is the store's own (``archived``, ``failed``, ``archived_actor_keys``,
    ``failures``). A fault in the projection ITSELF — the import, the store
    construction, the workspace listing — is not one actor's, so it is
    reported with ``actor_key: None``: naming an actor there would be a
    guess, and the whole point of this return value is that it stops
    guessing.

    ``correlation_id`` is the retiring GESTURE's token and it travels no
    further than the office writes: the row archive already carries its own
    ``persona_instance.retired`` event, and the office half is the part that
    was landing in a second, unjoinable correlation space.

    ``requested_by`` is the retire's actor (``agent_runtime.agents.identity.request_actor``), carried onto every
    ``office.actor.removed`` this reap emits so the office half says who removed the agent too
    (RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT).
    """

    try:
        from agent_runtime.office import OfficeStore

        return OfficeStore(event_log=store.event_log).archive_actors_for_instance(
            instance.id,
            reason="instance_reaped",
            correlation_id=correlation_id,
            requested_by=requested_by,
        )
    except Exception as exc:  # the retire is authoritative regardless
        logging.getLogger(__name__).warning(
            "office placement archive failed for %s", instance.id, exc_info=True
        )
        return _projection_fault(instance, exc)


def _projection_fault(instance: PersonaInstance, exc: Exception) -> dict[str, Any]:
    """The store-shaped outcome of a fault in the office projection itself (no actor named)."""
    return {
        "archived": 0,
        "failed": 1,
        "archived_actor_keys": [],
        "failures": [
            {
                "actor_key": None,
                "workspace_id": instance.workspace_id,
                "error": f"{type(exc).__name__}: {exc}",
            }
        ],
    }
