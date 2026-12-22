"""The desk a create asks for and the answer it gives: the placement payload, the slot policy, and the reply
builder that re-reads the actor.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.create.agent_create.request import AgentCreateRequest

__layer__ = "stores"


def placement_actor_payload(
    request: AgentCreateRequest,
    *,
    display_name: str,
    position: tuple[float, float] | None = None,
    persona_id: str | None = None,
    profile_id: str | None = None,
) -> dict[str, Any]:
    """The actor payload for a freshly minted placement.

    ``position`` is the operator's AIM, and ``None`` means they had none. A
    payload built without one carries no ``position`` key at all, and the store
    is then required to receive :func:`placement_position_policy` beside it —
    ``OfficeStore.upsert_actor`` resolves the slot under its own lock (M10) and
    refuses a positionless item outright when no policy came with it, so the
    pairing is enforced by the store rather than by convention here.

    Deliberately NOT filled with a stand-in when the aim is absent. A payload
    with a made-up origin would place an agent at ``(0, 0)`` and read as a
    deliberate placement forever, and once such a value exists it only has to
    survive one refactor to escape; a MISSING key cannot.

    Deliberately the SAME shape ``harness office actor-upsert`` takes on
    ``--actor-json`` and the launcher's ``officeActorPayloadsFromLayout``
    produces — one schema across three writers, so a lane switch can never read
    as an edit. It is instance-keyed by construction (``persona_instance_id``
    is the id the mint just returned).
    """

    item: dict[str, Any] = {
        "item_id": request.persona_instance_id,
        "persona_id": persona_id or request.persona_id,
        "kind": "agent",
        "folder": request.folder,
        "display_name": display_name,
    }
    if position is not None:
        x, y = position
        item["position"] = [x, y]
    return {
        "persona_id": persona_id or request.persona_id,
        "persona_instance_id": request.persona_instance_id,
        **({"backing_profile": profile_id} if profile_id else {}),
        "items": [item],
    }


def placement_slot_for(
    actors: Any, request: AgentCreateRequest
) -> tuple[float, float]:
    """The slot an UNAIMED create lands on (plan D2), given the floor it lands on.

    PURE — ``actors`` in, point out, no store and no clock — so the decision
    table is unit-testable directly and the caller decides which actor set to
    feed it. The store-facing half is :func:`placement_position_policy`.

    Scans the actors in the REQUEST's folder and returns the first free lattice
    slot. The lane is the AGENT lane whatever the folder is called, because this
    verb writes exactly one ``kind: "agent"`` item and nothing else (D6) — the
    desk lane's diagonal nudge exists to keep unaimed desks off the agent
    lattice, and there are no unaimed desks on this lane.

    The actor this create is about to write is excluded here rather than by the
    store. A write over its own row would otherwise read its OWN previous
    item as a blocker and move the agent one slot along on every retry — an
    idempotent replay that walks. The store hands over the whole live set
    because it cannot know which row is "mine"; this lane can, and does.
    """

    from agent_runtime.office import lane_offset_for_kind, next_free_slot, occupied_positions

    mine = request.persona_instance_id
    others = [
        actor
        for actor in actors or ()
        if getattr(actor, "persona_instance_id", None) != mine
    ]
    return next_free_slot(
        occupied_positions(others, folder=request.folder),
        lane_offset=lane_offset_for_kind("agent"),
    )


def placement_position_policy(request: AgentCreateRequest):
    """The hook ``OfficeStore.upsert_actor`` calls INSIDE ``office_lock``.

    WHERE THIS READ SITS RELATIVE TO ``office_lock``, AND WHY
    --------------------------------------------------------
    INSIDE it, as of H-H10. The store takes ``office_lock(workspace_id)``,
    scans the workspace, calls this, and writes — one acquisition across the
    read and the write, which is what closes M10: two creates that both omit a
    position can no longer compute the same free slot, because the second
    cannot scan until the first has written.

    It used to sit OUTSIDE, resolved by the caller and sent as an ordinary
    position, and that was forced rather than preferred: ``locks._file_lock`` is
    a real file lock held through a fresh ``open()`` per acquisition, so it is
    NOT reentrant, and wrapping the caller's read in a second ``office_lock``
    would have deadlocked the write it was meant to protect. The honest close
    was always "move the policy into the store", and that is what this is — the
    store supplies the SET and the lock, this supplies the arithmetic
    (:func:`placement_slot_for`) and the exclusion rule.

    THE SHORTFALL, named because the parameter type makes it askable. The store
    hands over the whole :class:`ActorScan`, so an incomplete floor is visible
    here. This lane proceeds on ``scan.actors`` anyway: an unreadable neighbour
    can at worst cost this placement one slot of overlap, which is the bounded,
    draggable, canvas-visible outcome the old cross-process race had — while
    refusing the create would cost the operator their agent over a file that has
    nothing to do with it. That is a choice this policy makes and states, not a
    fact the seam hides.
    """

    def _policy(scan) -> tuple[float, float]:
        return placement_slot_for(scan.actors, request)

    return _policy


def _live_actor(result: dict[str, Any]) -> Any | None:
    """The actor this reply is about, read off the live store, or ``None`` when it cannot be read or is
    another agent's."""

    from agent_runtime.office import OfficeStore

    workspace_id = result.get("workspace_id")
    actor_key = result.get("actor_key")
    if not workspace_id or not actor_key:
        return None
    try:
        actor = OfficeStore().get_actor(str(workspace_id), str(actor_key))
        if (actor.actor_key == actor_key and actor.workspace_id == workspace_id
                and actor.persona_instance_id == result.get("persona_instance_id")
                and actor.persona_id == result.get("persona_id")):
            return actor
        return None
    except Exception:  # NotFound, a decode fault, a gone surface
        return None


def _reply(result: dict[str, Any], *, observed: Any | None = None) -> dict[str, Any]:
    """THE builder of every seated answer: the one place ``actor``, ``position``, ``revision`` and
    ``actor_fresh`` are stamped.

    ``observed`` is the actor this call wrote or found. Without it (a replay) the live actor is read, because
    somebody may have dragged the agent since and a client adopts what it is told. When none can be read, the
    recorded row is returned unchanged with ``actor_fresh: False``. The ids are what this key decided and are
    never re-derived.
    """

    from agent_runtime.office import office_actor_wire_row

    result = dict(result)
    actor = observed if observed is not None else _live_actor(result)
    if actor is None:
        result["actor_fresh"] = False
        return result
    # The agent item's own position; the first item that has one when something else was added to the row.
    items = list(getattr(actor, "items", ()) or ())
    for candidate in [item for item in items if getattr(item, "kind", None) == "agent"] + items:
        raw = getattr(candidate, "position", None)
        if isinstance(raw, (list, tuple)) and len(raw) >= 2:
            result["position"] = [float(raw[0]), float(raw[1])]
            break
    result["actor"] = office_actor_wire_row(actor)
    result["revision"] = actor.revision
    result["actor_fresh"] = True
    return result
