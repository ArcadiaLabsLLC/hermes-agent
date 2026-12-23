"""The refusals a create answers before it writes anything: the caller backstop,
the request parse and its name rule, the unknown workspace, a receipt that
could not be opened, and a seat or an agent another request already made.

Each gate returns the refusal, or ``None`` (or its parsed value) to go on. All
of them run before the sequence's first write, which is what their
``rolled_back`` stamps rest on.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents import (
    _RESERVATION_ROLLED_BACK, AGENT_NAME_REQUIRED_MESSAGE, AGENT_NAME_REQUIRED_REASON, ERR_CONFLICT,
    ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, PHASE_INSTANCE, AgentCreateInvalid, AgentCreateOutcome,
    AgentCreateRequest, normalize_agent_create, refused,
)

__layer__ = "lanes"

#: Reservation faults answered ``ERR_CONFLICT``; every other code is ``ERR_HANDLER_FAILED``.
_RESERVATION_CONFLICTS = frozenset({"idempotency_conflict", "create_lock_unavailable"})


def refuse_only_read(realm_id: str | None, workspace_id: str, *, scope: str | None) -> AgentCreateOutcome | None:
    """An agent added to a realm this account may read and is KNOWN not to publish: the realm would never get it.
    Asked in the one sequence every add runs, a person's, an agent's own and the terminal's. A process Eternia tells
    nothing asks the serve; no answer, or a realm with no server, adds."""

    from agent_runtime.realm_membership import told_only_read
    from agent_runtime.store import RealmStore
    from agent_runtime.vocabulary import NotFound
    from agent_runtime.workspace_access import account_may_only_read

    if not realm_id:
        return None
    try:
        realm = RealmStore().get(realm_id)
    except (FileNotFoundError, NotFound):
        return None
    if not realm.server_id:
        return None
    only_read = account_may_only_read(realm, scope)
    # MUTATION: never ask the serve and test_an_agents_own_add's tool seats an agent the realm never gets.
    if only_read is None:
        only_read = told_only_read(realm.id)
    return only_read_refusal(workspace_id) if only_read else None


def only_read_refusal(workspace_id: str) -> AgentCreateOutcome:
    """``role_insufficient``, in the same words at every door."""

    said = ("This account may only read the realm this workspace is shared in, so an agent cannot be added to it. "
            "Someone who may publish the realm can add one.")
    return refused(ERR_CONFLICT, said, {"reason": "role_insufficient", "detail": said, "workspace_id": workspace_id,
                                        "rolled_back": True})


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


def refuse_standing(
    office: Any, request: AgentCreateRequest, receipt: Any, *, identity: tuple[str, str] | None
) -> AgentCreateOutcome | None:
    """A new request never takes a seat or an agent that stands, was retired, or was started by another request.

    ``identity`` is the persona and profile a create would make. This is also what keeps a receipt of an older
    shape, which nobody reads, from ending in a second agent.
    """

    from hermes_cli.profiles import get_profile_dir

    from agent_runtime.agents import agent_path

    if request.seated:
        reason = _seat_taken(office, request, receipt)
        if reason:
            return _taken(reason)
    if identity is not None and (agent_path(identity[0]).exists() or get_profile_dir(identity[1]).exists()):
        return _taken("placement_conflict")
    return None


_TAKEN_WORDS = {
    "instance_retired": "This place belonged to an agent that was removed.",
    "placement_conflict": "This agent was already made, or started, by an earlier request.",
    "instances_unreadable": "The agents could not be read, so nothing was made.",
}


def _taken(reason: str) -> AgentCreateOutcome:
    return refused(ERR_CONFLICT, _TAKEN_WORDS[reason], {"reason": reason, "phase": PHASE_INSTANCE, "rolled_back": True})


def _seat_taken(office: Any, request: AgentCreateRequest, receipt: Any) -> str | None:
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import ExactInstances
    from agent_runtime.agents import persona_instance_path

    instance_id = request.persona_instance_id
    if PersonaInstanceStore().retired_instance_archive_path(instance_id) is not None:
        return "instance_retired"
    exact = ExactInstances()
    try:
        canonical = exact.canonical(instance_id)
    except ValueError:
        return "instances_unreadable"
    taken = (canonical != instance_id or instance_id in exact.records or persona_instance_path(instance_id).exists()
             or receipt.claimed_by_another(instance_id) or not _desk_free(office, request.workspace_id, instance_id))
    return "placement_conflict" if taken else None


def _desk_free(office: Any, workspace_id: str, instance_id: str) -> bool:
    from agent_runtime.store import office_lock
    from agent_runtime.vocabulary import NotFound

    with office_lock(workspace_id):
        scan = office.scan_actors(workspace_id, include_archived=True)
        if scan.unreadable or any(instance_id in (a.actor_key, a.persona_instance_id) for a in scan.actors):
            return False
        try:
            return instance_id not in office.get_surface(workspace_id).archived_actor_keys
        except NotFound:
            return True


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
