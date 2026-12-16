"""The mint, the first durable write: the new agent (:func:`mint_new_agent`), the
seated instance and its chat root (:func:`mint_seated`) or the unseated
template (:func:`mint_template`), and the refusals the mint raises before it
writes (:data:`MINT_FAULTS`, answered through :func:`refuse_mint`).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from agent_runtime.agents.identity.persona_assignments.errors import RetiredPersonaInstanceError
from agent_runtime.chats import PersonaChatPersistenceError
from agent_runtime.agents.create.agent_create import recovery
from agent_runtime.agents.create.agent_create.attempt import CreateAttempt, MintedAgent, SeatedMint
from agent_runtime.agents.create.agent_create.outcome import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, PHASE_INSTANCE, AGENT_NAME_TAKEN_REASON, AgentCreateNameTaken, AgentCreateOutcome, refused

__layer__ = "lanes"

#: Makes the seated instance from the office store and the request: a new
#: agent's first (``AgentCreate.new_instance``) or one more of an existing one
#: (``AgentPlace.new_instance``).
NewInstance = Callable[[Any, Any], Any]


def mint_new_agent(store: Any, **identity: Any) -> Any:
    """THE making of a new agent: its own persona and profile, then, when the
    create names a workspace, its first instance seated there
    (``TASK-INDEPENDENT-AGENT-CREATION``), under the name rule. With no
    workspace it is the template only (``create_agent_template``): an instance
    never stands in no workspace.

    Checked and taken under the lock ``runtime.agent.duplicate`` names under, so
    two makers cannot both take one free name; a retry of the same placement or
    key returns its own agent before the name is asked
    (``create_independent_agent(refuse_taken_name=True)``). The one owner:
    ``runtime.agent.create`` and the argv ``--independent-agent`` both call it,
    so no door keeps its own lock-and-create (review w1118a.69).
    """

    from agent_runtime.agents.create.agent_duplicate import AGENT_NAME_LOCK
    from agent_runtime.store import agent_create_lock
    from agent_runtime.agents.identity.persona_assignments.independent import create_agent_template, create_independent_agent

    with agent_create_lock(AGENT_NAME_LOCK):
        if not identity.get("workspace_id"):
            # MUTATION: send this create to ``create_independent_agent`` and
            # test_an_unseated_create_makes_a_template_with_no_instance reddens.
            return create_agent_template(store, refuse_taken_name=True, **identity)
        return create_independent_agent(store, refuse_taken_name=True, **identity)


def mint_seated(
    attempt: CreateAttempt, new_instance: NewInstance
) -> SeatedMint | AgentCreateOutcome:
    """The roster row and its chat root, stamped with who asked, then the
    ``instance_minted`` receipt the resume reads.

    W3-H1: ``instance_ms`` is ONE number for the whole phase, so a recorder
    collects named spans from the sites inside ``add_instance`` (and from the
    ``spawned_by`` write below) and bills them to a LOG receipt, never to the
    client-visible ``phases`` block. See ``agent_create_phases``.
    """

    from agent_runtime.agents.create.agent_create_phases import CreateSubphases, log_create_subphases, using_create_subphases
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    request = attempt.request
    started = time.monotonic()
    subphases = CreateSubphases()
    try:
        with using_create_subphases(subphases):
            store = PersonaInstanceStore(before_insert=lambda row: recovery.journal_instance(attempt, row))
            instance = new_instance(store, request)
    except tuple(MINT_FAULTS) as exc:
        if attempt.reservation.record.artifacts.get("instance_hash"):
            return recovery.uncertain(attempt.reservation.record)
        recovery.discard_unminted(attempt)
        return refuse_mint(exc, placement_id=request.placement_id)
    # Who the agent was spawned by, deliberately NOT ``updated_by`` (the author
    # of the office WRITE), so the argv and RPC lanes leave the same row.
    # MUTATION: stamp "operator" whatever asked and test_the_tool_places_a_numbered_instance_that_names_the_asking_instance reddens.
    recovery.require_owned(attempt.reservation.record, instance)
    instance_ms = attempt.elapsed_ms(started)
    # Logged here, where the mint's span CLOSES: every arm after it is a
    # placement failure whose cost belongs to ``placement_ms``.
    log_create_subphases(subphases, persona_id=request.persona_id, instance_ms=instance_ms)
    attempt.reservation.mark_instance_minted(
        persona_instance_id=instance.id,
        placement_id=request.placement_id,
    )
    return SeatedMint(instance=instance, instance_ms=instance_ms)


def mint_template(attempt: CreateAttempt) -> MintedAgent | AgentCreateOutcome:
    """The unseated create's one write: the new agent's persona and profile, a
    template with no instance or chat. A crash before the done receipt
    leaves the reserved intent to find its own verified profile."""

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    request = attempt.request
    started = time.monotonic()
    try:
        agent = mint_new_agent(
            PersonaInstanceStore(),
            source_persona_id=request.persona_id,
            source_instance_id=request.source_instance_id,
            creation_key=request.idempotency_key,
            reservation_owner=request.reservation_owner,
            display_name=request.display_name,
        )
    except (AgentCreateNameTaken, ValueError) as exc:
        recovery.discard_unminted(attempt)
        return refuse_mint(exc, placement_id="")
    return MintedAgent(agent=agent, agent_ms=attempt.elapsed_ms(started))


# ── the mint's refusals ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class MintFault:
    """One row of :data:`MINT_FAULTS`: the code, the exception's evidence block
    (its ``reason`` first), and the ``next_expected`` sentence if the row has one."""

    code: int
    evidence: Callable[[Any], dict[str, Any]]
    next_expected: str | None = None


def _reason(reason: str) -> Callable[[Any], dict[str, Any]]:
    return lambda _exc: {"reason": reason}


def _name_taken(exc: Any) -> dict[str, Any]:
    return {"reason": AGENT_NAME_TAKEN_REASON, "name": exc.name}


def _persist_failed(exc: Any) -> dict[str, Any]:
    # Same typed vocabulary as the argv open-chat lane's frame, so a launcher
    # that decodes it from ``mission-chat`` reads this refusal too.
    from agent_runtime.chat_turn import ChatErrorKind

    return {
        "reason": str(ChatErrorKind.CHAT_SESSION_PERSIST_FAILED),
        "persistence_operation": exc.operation,
    }


#: A refusal the mint raises BEFORE its first write -> the create's answer,
#: looked up along the exception's MRO (a subclass answers as its nearest
#: listed base). Every row is ``rolled_back: True`` and none compensates:
#: nothing was written under this key, which each row's inventory showed on a
#: throwaway store root (the only path left is the empty
#: ``locks/agent_creates/<digest>.lock`` every attempt takes).
#:
#: * ``agent_name_taken``: refused under the name lock, before
#:   ``create_independent_agent`` writes a persona, a profile or a roster row.
#: * ``instance_retired``: the placement id is a retirement tombstone's;
#:   ``assert_bindable`` decides it before the chat root is made durable.
#: * ``instance_invalid``: ``add_instance``'s validation prologue (a blank
#:   placement token, a placement id another persona owns), above
#:   ``assert_bindable`` and so above the first write.
#: * ``chat_session_persist_failed``: the chat root could not be made durable,
#:   so nothing was bound and no phantom root is answered ``ok`` (live
#:   2026-08-20: such an agent refused every message ``unknown_chat_session``).
#:   No receipt was recorded, so same-key and fresh-key retries are the SAME
#:   operation and ``next_expected`` does not ask for the key.
MINT_FAULTS: Final[Mapping[type[BaseException], MintFault]] = MappingProxyType(
    {
        AgentCreateNameTaken: MintFault(ERR_CONFLICT, _name_taken),
        RetiredPersonaInstanceError: MintFault(ERR_CONFLICT, _reason("instance_retired")),
        ValueError: MintFault(ERR_INVALID_PARAMS, _reason("instance_invalid")),
        PersonaChatPersistenceError: MintFault(
            ERR_HANDLER_FAILED,
            _persist_failed,
            next_expected=(
                "restore canonical persona chat transcript storage "
                "and retry the gesture; nothing was recorded under "
                "this idempotency_key"
            ),
        ),
    }
)


def refuse_mint(exc: Exception, *, placement_id: str) -> AgentCreateOutcome:
    """The mint fault's answer; a fault no row names is re-raised unchanged."""

    row = next((MINT_FAULTS[kind] for kind in type(exc).__mro__ if kind in MINT_FAULTS), None)
    if row is None:
        raise exc
    return refused(
        row.code,
        exc,
        {
            **row.evidence(exc),
            **({"placement_id": placement_id} if placement_id else {}),  # an unseated create has none
            "phase": PHASE_INSTANCE,
            "rolled_back": True,
            **({"next_expected": row.next_expected} if row.next_expected else {}),
        },
    )
