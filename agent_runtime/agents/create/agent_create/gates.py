"""The refusals a create answers before it writes anything: the caller backstop,
the request parse and its name rule, the unknown workspace, and a reservation
that could not be opened.

Each gate returns the refusal, or ``None`` (or its parsed value) to go on. All
of them run before ``mark_instance_minted``, the sequence's first durable
write, which is what their ``rolled_back`` stamps rest on.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.create.agent_create.outcome import _RESERVATION_ROLLED_BACK, ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, AGENT_NAME_REQUIRED_MESSAGE, AGENT_NAME_REQUIRED_REASON, AgentCreateInvalid, AgentCreateOutcome, refused
from agent_runtime.agents.create.agent_create.request import AgentCreateRequest, normalize_agent_create

__layer__ = "lanes"

#: Reservation faults answered ``ERR_CONFLICT``; every other code is ``ERR_HANDLER_FAILED``.
_RESERVATION_CONFLICTS = frozenset({"idempotency_conflict", "create_lock_unavailable"})


def refuse_unauthorized(authority: Any, *, method: str) -> AgentCreateOutcome | None:
    """The authorization backstop (Stage A6, plan H-H13), FIRST of all: *authority* is the serve's
    ``AuthorizedCaller`` (minted by the serve's dispatch or the CLI entry), asked again for *method*.

    Before ``normalize_agent_create``: nothing is read, nothing is constructed,
    no reservation lock is taken, so ``rolled_back: True`` is its literal
    reading (the launcher renders a missing stamp as "the placement could not
    be undone").
    """

    from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal

    # MUTATION: answer None here and test_a_guarded_agent_verb_refuses_a_call_with_no_serve_authority sees a create
    # with no authority place an agent.
    denied = authority_refusal(authority, method=method, tier=TIER_CONSOLE)
    if denied is None:
        return None
    return refused(
        ERR_HANDLER_FAILED,
        f"{method} requires the {denied.tier} tier",
        {**denied.refusal_data(), "rolled_back": True},
    )


def parse_request(
    params: dict[str, Any], *, persona: Any, seat_optional: bool, names_a_new_agent: bool,
) -> AgentCreateRequest | AgentCreateOutcome:
    """The parsed request, or the refusal of it.

    ``rolled_back: True`` on every arm, structurally: :func:`normalize_agent_create`
    runs before ``OfficeStore`` is even constructed, so no roster row, chat root,
    placement or receipt can exist for it to have left behind. An absent stamp
    is not neutral: the launcher reads it as ``false`` and would send the
    operator to look for wreckage that cannot exist.

    A verb that names a NEW agent refuses a nameless request here too
    (``agent_name_required``): the runtime never invents a name for a new agent
    (Eternia ``bundled-agents-stay-one-agent-design.md`` § 4), so the seat-label
    numbering ("Neko Mission Lead · 2") is never an agent's name.
    """

    try:
        request = normalize_agent_create(params, persona=persona, seat_optional=seat_optional)
    except AgentCreateInvalid as exc:
        return refused(ERR_INVALID_PARAMS, exc, {"reason": exc.reason, "rolled_back": True})
    if names_a_new_agent and request.display_name is None:
        return refused(
            ERR_INVALID_PARAMS,
            AGENT_NAME_REQUIRED_MESSAGE,
            {"reason": AGENT_NAME_REQUIRED_REASON, "rolled_back": True},
        )
    return request


def refuse_unknown_workspace(store: Any, request: AgentCreateRequest) -> AgentCreateOutcome | None:
    """``workspace_not_found``, before the reservation and before any store write.

    The ONE refusal that must leave no receipt behind, or a client fixing a typo
    would be answered with its own stale error under the same key. The
    canonical workspace record is the authority, not whether a scene consumer
    has already requested its office surface (the placement writer creates that
    surface under its lock). Inventoried on a throwaway store root, this arm
    changes NOTHING, not even the ``locks/agent_creates/<digest>.lock`` its
    siblings take, so ``rolled_back: True`` is its literal reading. No
    ``phase``: neither half of the sequence was attempted, and the launcher
    documents ``null`` for exactly that.
    """

    if store.workspace_resolves(request.workspace_id):
        return None
    return refused(
        ERR_NOT_FOUND,
        f"unknown workspace: {request.workspace_id}",
        {
            "reason": "workspace_not_found",
            "workspace_id": request.workspace_id,
            "rolled_back": True,
        },
    )


def refuse_reservation(exc: Any) -> AgentCreateOutcome:
    """An ``AgentCreateReservationError``'s answer.

    The three faults do NOT agree about what survives them, so ``rolled_back``
    is read per code from :data:`_RESERVATION_ROLLED_BACK` (a code missing
    there gets no stamp). No ``phase``: ``reserve_agent_create`` raises before
    the mint is attempted, so neither half has a verdict.
    """

    refusal_data: dict[str, Any] = {"reason": exc.code}
    if exc.code in _RESERVATION_ROLLED_BACK:
        refusal_data["rolled_back"] = _RESERVATION_ROLLED_BACK[exc.code]
    code = ERR_CONFLICT if exc.code in _RESERVATION_CONFLICTS else ERR_HANDLER_FAILED
    return refused(code, exc, refusal_data)
