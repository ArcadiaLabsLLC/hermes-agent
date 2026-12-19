"""After the mint: the placement (the second durable write), the reply it
shapes, the skills phase, and the ``done`` receipt and roster announce; or,
for an unseated create, the template's answer.

``instance`` and ``placement`` are the pair the reservation joins: a placement
fault compensates the mint away (``placement_faults.refuse_placement``).
``skills`` is deliberately NOT in that join (D4): its refusals keep the agent,
and the same idempotency key re-enters at the skills phase alone
(``resume.resume_skills``).
"""

from __future__ import annotations

import time
from typing import Any

from agent_runtime.agents.create.agent_create import recovery
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused
from agent_runtime.agents.create.agent_create.outcome import refused
from agent_runtime.agents.create.agent_create.attempt import CreateAttempt, MintedAgent, SeatedMint
from agent_runtime.agents.create.agent_create.outcome import AgentCreateOutcome, AgentCreateSkillsRefused, _skills_refusal
from agent_runtime.agents.create.agent_create.phases import _inherited_skills_ack, _reply, _stamp_fresh_skills, run_skills_phase
from agent_runtime.agents.create.agent_create.placement_faults import refuse_placement

__layer__ = "lanes"


def answer(result: dict[str, Any]) -> AgentCreateOutcome:
    """A reply this attempt did work for: ``idempotent_replay: False``."""

    return AgentCreateOutcome(result={**result, "idempotent_replay": False})


def finish_seated(attempt: CreateAttempt, minted: SeatedMint) -> AgentCreateOutcome:
    """Place the instance, shape the reply, run the skills phase, mark ``done``
    and announce the roster."""

    from agent_runtime.agents.identity.roster import persona_profiles

    placement_started = time.monotonic()
    # The instance holds no profile: its persona's is the seat's and the reply's.
    profile = persona_profiles().get(minted.instance.persona_id)
    actor = place(attempt, minted.instance, profile=profile)
    if isinstance(actor, AgentCreateOutcome):
        return actor
    result = seated_result(attempt, minted, actor, profile=profile, placement_ms=attempt.elapsed_ms(placement_started))
    refusal = skills_step(
        attempt, result, instance_id=minted.instance.id,
        record_request=attempt.request.skills is not None, since=time.monotonic(),
    )
    if refusal is not None:
        return refusal
    _announce_roster()
    return answer(result)


def place(attempt: CreateAttempt, instance: Any, *, profile: str | None) -> Any:
    """The second durable write; a store fault compensates the mint away.

    D2/M10: the aim if there was one, otherwise the policy, resolved by the
    STORE inside the office lock. ``write_seat`` is the ONE seating write (the
    argv ``--add-instance`` doors seat through it too), and it carries the
    request's ``correlation_id`` to the placement's domain event (CI-4,
    EG-2.3), re-normalized there so a long id degrades to "no id".
    """

    from agent_runtime.agents.create.agent_create.seat import write_seat

    request = attempt.request
    try:
        committed = recovery.observed_actor(attempt)
        if committed is not None:
            return committed
        return write_seat(
            attempt.store, request, display_name=instance.display_name,
            persona_id=instance.persona_id, profile_id=profile,
            updated_by=attempt.updated_by,
            before_insert=lambda actor: recovery.journal_actor(attempt, actor),
        )
    except Exception as exc:
        # A store may raise after commit. Only the locked, journaled image
        # proves this operation wrote the actor now visible on the map.
        try:
            committed = recovery.observed_actor(attempt)
            if committed is not None:
                return committed
        except Exception:
            return recovery.uncertain(attempt.reservation.record, "placement")
        return refuse_placement(
            exc,
            attempt.reservation,
            instance_id=instance.id,
            placement_id=request.placement_id,
            workspace_id=request.workspace_id,
        )


def seated_result(
    attempt: CreateAttempt, minted: SeatedMint, actor: Any, *, profile: str | None, placement_ms: int
) -> dict[str, Any]:
    """The seated reply: what this call DECIDED (identity and timings) here,
    and what it OBSERVED (``actor``/``position``/``revision``/``actor_fresh``)
    stamped by :func:`_reply` from the actor the store just returned, the row
    the client adopts."""

    request, instance = attempt.request, minted.instance
    result: dict[str, Any] = {
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "profile_id": profile,
        "placement_id": request.placement_id,
        "display_name": instance.display_name,
        "default_chat_session_id": instance.default_chat_session_id,
        **_client_scope(request),
        "actor_key": actor.actor_key,
        "workspace_id": request.workspace_id,
        "phases": {
            "instance_ms": minted.instance_ms,
            "placement_ms": placement_ms,
            "total_ms": attempt.elapsed_ms(),
        },
    }
    result = _reply(result, observed=actor)
    if request.correlation_id:
        result["correlation_id"] = request.correlation_id
    return result


def skills_step(
    attempt: CreateAttempt, result: dict[str, Any], *, instance_id: str, record_request: bool, since: float,
) -> AgentCreateOutcome | None:
    """Phase 3 (plan S4 / D5) on ``result``, then the ``done`` receipt; the
    refusal, or ``None`` when ``result`` is the answer.

    No ``skills`` sent: ``skill_overrides`` stays ``None`` (inherit the
    persona's, live) and NOTHING is written, not even an empty list, which
    would be a different agent (D5); the ack block is still present, so a
    client reads one shape. Otherwise, with ``record_request``, the receipt
    goes to ``placed`` carrying the request BEFORE the phase runs, which is
    what makes a crash mid-install resumable at this phase alone. ``total_ms``
    is re-stamped, or it would under-report the cost this plan made visible.
    """

    requested = attempt.request.skills
    if requested is None:
        skills_ack = _inherited_skills_ack()
    else:
        if record_request:
            attempt.reservation.mark_placed(result, skills=list(requested))
        try:
            attempt.authorize_skills(resume=True)
            skills_ack = run_skills_phase(requested, instance_id=instance_id)
        except AgentEditRefused as exc:
            return refused(exc.code, exc, {**exc.data, "phase": "skills", "rolled_back": False,
                                           "persona_instance_id": instance_id})
        except AgentCreateSkillsRefused as exc:
            return _skills_refusal(exc, instance_id=instance_id)
    _stamp_fresh_skills(result, skills_ack)
    result["phases"] = {
        **(result.get("phases") or {}),
        "skills_ms": attempt.elapsed_ms(since),
        "total_ms": attempt.elapsed_ms(),
    }
    attempt.reservation.mark_done(result, skills=list(requested) if requested is not None else None)
    return None


def finish_unseated(attempt: CreateAttempt, minted: MintedAgent) -> AgentCreateOutcome:
    """The unseated create's answer: the agent, a template, and nothing seated.

    No ``persona_instance_id`` or ``default_chat_session_id``: no instance was
    made, so there is no chat yet; the agent's first New chat places one in
    the Default workspace (``staff.reuse_or_place``). No ``placement_id``,
    ``actor_key``, ``workspace_id``, ``position``, ``actor``, ``revision``,
    ``actor_fresh`` or ``skills`` either: nothing was seated, and the agent
    inherits its persona's skills. ``client_scope`` is echoed as asked.
    """

    request, agent = attempt.request, minted.agent
    result: dict[str, Any] = {
        "persona_id": agent.id,
        "profile_id": agent.hermes_profile,
        "display_name": agent.display_name,
        **_client_scope(request),
        "phases": {"agent_ms": minted.agent_ms, "total_ms": attempt.elapsed_ms()},
    }
    if request.correlation_id:
        result["correlation_id"] = request.correlation_id
    attempt.reservation.mark_done(result, skills=None)
    _announce_roster()
    return answer(result)


def _client_scope(request: Any) -> dict[str, Any]:
    return {"client_scope": request.client_scope} if request.client_scope is not None else {}


def _announce_roster() -> None:
    # S2c: tell every paired install our roster moved. Off-thread and swallowed
    # inside ``announce_roster_changed``: a slow install on the far side of a
    # LAN must never be the reason a create takes five seconds.
    from agent_runtime.devices import announce_roster_changed

    announce_roster_changed()
