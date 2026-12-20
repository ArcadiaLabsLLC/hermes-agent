"""An agent instance added to a workspace stands on that workspace's office level.

Seen 2026-11-20 on the owner's install (Eternia row
``MC-AGENTS-A-LEAD-ADDED-LAST-NIGHT-ARE-NOT-ON-THE-OFFICE-LEVEL``): Neko Mission
Lead Beta ran ``hermes harness persona instance create --persona dev --add-instance
--placement-id dev_agent_<hex> --workspace-id ws_testv4_afb811 ...`` from its
terminal. The instance record landed with ``workspace_id: ws_testv4_afb811`` and
no office actor did, so Launcher Dev Agent 2 and 3 were teammates in every list
and absent from the testv4 level. ``runtime.agent.place`` (the
``agent_add_instance`` tool's door) wrote the actor; the two argv doors
(``persona instance create --add-instance`` and ``persona instance open-chat
--add-instance``) stopped at the instance record.

This module is the ONE seating write: :func:`write_seat` builds the actor payload
and lets the store pick the free desk inside its lock. ``finish.place`` calls
it. The old argv doors no longer mint on their own
(RT-THE-OLD-CREATE-NO-LONGER-PLACES-OR-COPIES-AN-AGENT): ``persona instance create --add-instance``
runs ``runtime.agent.place``'s sequence, and ``open-chat --add-instance`` is refused. An instance
already standing in its workspace is never seated twice, so a re-bind, a resumed
create, or a launcher upsert onto the same actor key never makes a second desk.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.create.agent_create.phases import placement_actor_payload, placement_position_policy

__layer__ = "stores"
__all__ = ["write_seat"]


def write_seat(
    store: Any,
    request: Any,
    *,
    display_name: str,
    persona_id: str,
    profile_id: str | None,
    updated_by: str,
    before_insert: Any = None,
) -> Any:
    """Write ``request``'s instance's actor on ``request.workspace_id``; the stored actor.

    The aim when the request has one, else the layout policy, resolved by the store
    inside ``office_lock`` against the actors this write lands beside
    (``placement_position_policy``). Store faults propagate: the caller decides
    whether one compensates a mint (``finish.place``) or is reported.
    """

    payload = placement_actor_payload(
        request, display_name=display_name, position=request.position,
        persona_id=persona_id, profile_id=profile_id,
    )
    position_policy = None if request.position is not None else placement_position_policy(request)
    return store.upsert_actor(
        request.workspace_id,
        payload,
        updated_by=updated_by,
        correlation_id=request.correlation_id,
        position_policy=position_policy,
        before_insert=before_insert,
    )
