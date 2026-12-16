"""What a receipt already on disk means: :data:`RESUME_ACTIONS`, one step per
reservation state (``agent_create_reservations.STATE_*``).

A key with no receipt is not a row; ``perform`` mints for it. Every action
answers with the outcome, except :func:`resume_placement`, which hands the
already-minted instance on to the placement. Re-minting on any of them would
be the duplicate-agent bug the ledger exists to prevent.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from types import MappingProxyType
from typing import Any, Final

from agent_runtime.agents.create.agent_create_reservations import STATE_DONE, STATE_INSTANCE_MINTED, STATE_PLACED, STATE_ROLLED_BACK
from agent_runtime.agents.create.agent_create.attempt import CreateAttempt, SeatedMint
from agent_runtime.agents.create.agent_create.finish import answer, skills_step
from agent_runtime.agents.create.agent_create.outcome import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_NOT_FOUND, PHASE_INSTANCE, AgentCreateOutcome, refused
from agent_runtime.agents.create.agent_create.phases import _reply

__layer__ = "lanes"

#: ``reserved_instance_missing``'s cure, same-key FIRST: the receipt stays at
#: ``instance_minted`` and so stays resumable.
_MISSING_INSTANCE_NEXT = (
    "this idempotency_key's receipt still names a minted "
    "persona instance that cannot be read; restore that "
    "instance and retry with the SAME idempotency_key to "
    "resume the placement, or retire it and retry the "
    "gesture with a NEW idempotency_key"
)


def replay(attempt: CreateAttempt, record: Any) -> AgentCreateOutcome:
    """``done``: the recorded reply, with the actor re-read and no second write.

    Through THE builder with nothing observed (:func:`_reply`), so a client
    that adopts the actor adopts the row as it is NOW. An unseated create has
    no actor to re-read: its recorded reply IS the agent as it was made.
    """

    if not attempt.request.seated:
        return AgentCreateOutcome(result={**record.result, "idempotent_replay": True})
    return AgentCreateOutcome(result={**_reply(record.result), "idempotent_replay": True})


def resume_skills(attempt: CreateAttempt, record: Any) -> AgentCreateOutcome:
    """``placed``: both writes landed under this key; re-enter at the skills phase alone.

    The recorded ack is NOT the reply: the actor has been mutable since (an
    operator drags the agent while looking up the skill id they mistyped), so
    it is re-read through :func:`_reply` exactly as the ``done`` arm does. The
    skills are the CURRENT request's, not the receipt's, or the corrected
    retry would be refused for the old typo forever. ``idempotent_replay`` is
    ``False``: this attempt DID work.
    """

    instance_id = record.persona_instance_id or ""
    if not instance_id or not record.result:
        # A shape this code never writes (``mark_placed`` always runs on a
        # record carrying both), answered with the module's unusable-receipt
        # reason and NOT rolled back: whatever it names may well be standing.
        return refused(
            ERR_HANDLER_FAILED,
            "agent-create reservation is at 'placed' but names no "
            "instance or no recorded result",
            {"reason": "reservation_corrupt", "rolled_back": False},
        )
    skills_started = time.monotonic()
    result = _reply(record.result)
    requested = attempt.request.skills
    record_request = requested is not None and list(requested) != list(record.skills or [])
    refusal = skills_step(
        attempt, result, instance_id=instance_id, record_request=record_request, since=skills_started,
    )
    return refusal if refusal is not None else answer(result)


def refuse_rolled_back(attempt: CreateAttempt, record: Any) -> AgentCreateOutcome:
    """``rolled_back``: the placement id is burned by the retirement tombstone
    (D-A3), so this key can never complete; say so again rather than invent a
    placement the client did not predict."""

    return refused(
        ERR_CONFLICT,
        "this create was already attempted and rolled back; "
        "retry as a new gesture with a new idempotency_key",
        {**record.failure, "rolled_back": True, "idempotent_replay": True},
    )


def resume_placement(attempt: CreateAttempt, record: Any) -> SeatedMint | AgentCreateOutcome:
    """``instance_minted``: the mint happened (or its compensation could not);
    read that instance back and go on to place it.

    An unreadable instance is answered ``rolled_back: False``, the opposite of
    its siblings: the ``instance_minted`` receipt was on disk before this
    attempt began and this attempt removes nothing, so "nothing was written"
    would be a lie. ``False`` also makes the launcher publish
    ``persona_instance_id`` as ``orphanInstanceId``, the id the operator needs.
    It is deliberately NOT a compensation site: the row cannot be retired (it
    is the row we could not read), and marking the receipt ``rolled_back``
    would burn the placement id (D-A3) over an instance that may be unreadable
    for a minute.
    """

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    request = attempt.request
    attempt.request = replace(request, placement_id=record.placement_id or request.placement_id)
    try:
        instance = PersonaInstanceStore().get(record.persona_instance_id or request.persona_instance_id)
    except Exception as exc:
        return refused(
            ERR_NOT_FOUND,
            f"reserved instance is gone: {exc}",
            {
                "reason": "reserved_instance_missing",
                "persona_instance_id": record.persona_instance_id,
                "phase": PHASE_INSTANCE,
                "rolled_back": False,
                "next_expected": _MISSING_INSTANCE_NEXT,
            },
        )
    from agent_runtime.agents.create.agent_create.recovery import require_owned

    require_owned(record, instance)
    return SeatedMint(instance=instance)


#: What a receipt already on disk means, keyed by the reservation's state.
RESUME_ACTIONS: Final[
    Mapping[str, Callable[[CreateAttempt, Any], SeatedMint | AgentCreateOutcome]]
] = MappingProxyType(
    {
        STATE_DONE: replay,
        STATE_PLACED: resume_skills,
        STATE_ROLLED_BACK: refuse_rolled_back,
        STATE_INSTANCE_MINTED: resume_placement,
    }
)
