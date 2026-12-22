"""After the mint: the desk, the second store write, and the answer; or an unseated create's answer.

:func:`try_desk` asks the office every refusal before anything is made, so a desk it refuses costs nothing. A desk
that still cannot be written afterwards leaves the agent standing, and the same press finishes it.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import StaleRevision, SyncConflict
from agent_runtime.agents.create.agent_create.outcome import ERR_CONFLICT, ERR_HANDLER_FAILED, PHASE_PLACEMENT, AgentCreateOutcome, refused
from agent_runtime.agents.create.agent_create.phases import _reply
from agent_runtime.agents.create.agent_create.seat import write_seat

__layer__ = "lanes"

_DESK_NEXT = "the agent was made and has no desk yet; retry with the SAME idempotency_key to give it one"


def try_desk(office: Any, request: Any, *, persona_id: str, updated_by: str) -> AgentCreateOutcome | None:
    """The office's refusal of this desk, or ``None``; nothing is made and nothing is written."""

    try:
        write_seat(office, request, display_name=request.display_name or request.default_display_name,
                   persona_id=persona_id, profile_id=None, updated_by=updated_by, dry_run=True)
    except Exception as exc:
        return _desk_refused(exc, request, made=False)
    return None


def place(office: Any, request: Any, instance: Any, *, profile: str | None, updated_by: str) -> Any:
    """The instance's actor: the one that stands, or the one written now; or the refusal."""

    try:
        return standing_actor(office, request, instance) or write_seat(
            office, request, display_name=instance.display_name, persona_id=instance.persona_id, profile_id=profile,
            updated_by=updated_by,
        )
    except Exception as exc:
        # The office may raise after its write landed.
        try:
            actor = standing_actor(office, request, instance)
        except Exception:
            actor = None
        return actor or _desk_refused(exc, request, made=True)


def standing_actor(office: Any, request: Any, instance: Any) -> Any | None:
    if not office.actor_exists(request.workspace_id, instance.id):
        return None
    actor = office.get_actor(request.workspace_id, instance.id)
    if actor.persona_instance_id != instance.id or actor.persona_id != instance.persona_id:
        raise ValueError("Another agent stands on this desk.")
    return actor


def _desk_refused(exc: Exception, request: Any, *, made: bool) -> AgentCreateOutcome:
    conflict = isinstance(exc, (StaleRevision, SyncConflict, ValueError))
    return refused(ERR_CONFLICT if conflict else ERR_HANDLER_FAILED, exc, {
        "reason": "placement_failed", "phase": PHASE_PLACEMENT, "placement_reason": type(exc).__name__,
        "workspace_id": request.workspace_id, "rolled_back": not made,
        **({"persona_instance_id": request.persona_instance_id, "next_expected": _DESK_NEXT} if made else {}),
    })


def seated_result(request: Any, instance: Any, actor: Any, *, profile: str | None, phases: dict[str, int]) -> dict[str, Any]:
    """The seated answer: the ids this key decided, and the actor the client adopts (:func:`_reply`)."""

    return _reply({
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "profile_id": profile,
        "placement_id": request.placement_id,
        "display_name": instance.display_name,
        "default_chat_session_id": instance.default_chat_session_id or request.session_id,
        "actor_key": actor.actor_key,
        "workspace_id": request.workspace_id,
        "phases": phases,
        **_echoed(request),
    }, observed=actor)


def unseated_result(request: Any, agent: Any, *, phases: dict[str, int]) -> dict[str, Any]:
    """The unseated answer: the agent, a template. It names no instance, chat or desk, because none was made; the
    agent's first New chat places one in the Default workspace (``staff.reuse_or_place``)."""

    return {
        "persona_id": agent.id,
        "profile_id": agent.hermes_profile,
        "display_name": agent.display_name,
        "phases": phases,
        **_echoed(request),
    }


def _echoed(request: Any) -> dict[str, Any]:
    asked = {"client_scope": request.client_scope, "correlation_id": request.correlation_id or None}
    return {name: value for name, value in asked.items() if value is not None}
