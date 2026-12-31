"""``perform_agent_create`` — the ONE create sequence (``runtime.agent.create``), and ``perform_agent_place``
beside it.

``gates`` (authorize, parse, workspace) -> the key's receipt -> answered before: the recorded answer. Else what is
still missing is made, in this order: the agent or seat (``mint``), its desk (``finish``), the answer. Nothing is
undone: a desk the office refuses is refused before anything is made, and a try that was cut short is finished by
the same press.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from agent_runtime.agents import (
    ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_NOT_FOUND, PHASE_INSTANCE, AgentCreateNameTaken, AgentCreateOutcome,
    AgentEditRefused, AgentStore, install_id, name_is_taken, placed_seat_display_name, refused, unowned_profile_agents)
from agent_runtime.agent_lifecycle.agent_create_reservations import (
    AgentCreateReservationError, digest_of, placement_lock, reserve_agent_create)
from agent_runtime.agent_lifecycle.finish import place, seated_result, standing_actor, try_desk, unseated_result
from agent_runtime.agent_lifecycle.independent import planned_identity
from agent_runtime.agent_lifecycle.phases import _reply
from agent_runtime.agent_lifecycle.gates import (
    parse_request, refuse_only_read, refuse_reservation, refuse_standing, refuse_unauthorized, refuse_unknown_workspace)
from agent_runtime.agent_lifecycle.mint import MINT_FAULTS, mint_new_agent, mint_seated, mint_template, refuse_mint, standing_instance
from agent_runtime.chat_binding import add_instance
from agent_runtime.store import agent_create_lock
from agent_runtime.vocabulary import (
    STDIO_OWNER, AgentPersona, NotFound, is_profile_persona, persona_chat_session_id_for)

__layer__ = "lanes"


def perform_agent_create(
    params: dict[str, Any],
    *,
    updated_by: str = "operator",
    persona: Any | None = None,
    authority: Any,
    agents_own: bool = False,
) -> AgentCreateOutcome:
    """ONE call makes a new agent and, in a workspace, gives it a seat: roster row, chat root and desk together.

    Name the source persona and the new agent, and give one retry key: ``request_id`` with ``install_id``, or
    ``idempotency_key``. A workspace asks for a seat; without one only the independent template is made. A create
    without a name is refused ``agent_name_required``, a taken one ``agent_name_taken``: the runtime never invents
    a name for an agent.

    ``position`` absent means the client did not aim, and the layout policy picks the slot
    (:func:`placement_position_policy`).

    Result::

        {persona_instance_id, persona_id, profile_id, placement_id, display_name,
         default_chat_session_id, actor_key, revision, workspace_id,
         position: [x, y], actor: {...}, actor_fresh: bool,
         phases: {instance_ms, placement_ms, total_ms}, idempotent_replay}

    ``actor`` is the row as stored, in ``runtime.office.get``'s shape. On an ``idempotent_replay`` it is re-read,
    so a client adopts the agent where it is now; ``actor_fresh`` is ``false`` when it could not be read.

    The seat is written before the desk, never after: a desk with no agent behind it is a row nothing can thread,
    an agent without a desk is visible and the same press gives it one. ``rolled_back`` in a refusal says whether
    nothing of this press stands.

    A source that is a Hermes profile no agent runs on becomes the agent itself (:class:`AgentFromProfile`).

    ``persona`` is the CLI's pre-resolved persona, for its naming. ``authority`` is the authorization backstop: the
    serve's ``AuthorizedCaller``, asked again here, so a lane that forgot to ask cannot reach the verb. Every lock
    in the path is a cross-process FILE lock, so this is correct with or without a live serve beside it.
    ``agents_own`` is an agent's own ask from its terminal: ``client_scope`` then only says whose its chat is.
    """

    picked = _picked_profile(params) if persona is None else None
    create = AgentCreate if picked is None else AgentFromProfile
    return create(params, updated_by=updated_by, persona=picked or persona, authority=authority,
                  agents_own=agents_own).run()


def _picked_profile(params: dict[str, Any]) -> AgentPersona | None:
    """The agent of the profile *params* pick as their source: unsaved while no agent runs on it, or the one an
    earlier try of this same press saved."""

    wanted = params.get("persona_id")
    if not isinstance(wanted, str) or not is_profile_persona(wanted) or params.get("source_instance_id") is not None:
        return None
    try:
        saved = AgentStore().get(wanted)
    except NotFound:
        return next((agent for agent in unowned_profile_agents() if agent.id == wanted), None)
    # MUTATION: answer None here and test_a_pick_cut_short_is_finished_by_the_same_press reddens.
    return saved if saved.readiness.get(_PICKED_BY) == _press_key(params) else None


def _press_key(params: dict[str, Any]) -> str:
    return str(params.get("request_id") or params.get("idempotency_key") or "").strip()


def perform_agent_place(
    params: dict[str, Any],
    *,
    updated_by: str = "operator",
    persona: Any | None = None,
    authority: Any,
    requested_by: str = "operator",
    agents_own: bool = False,
) -> AgentCreateOutcome:
    """``runtime.agent.place``: put an EXISTING agent on a desk — one more instance of it.

    The same sequence, params, reply and refusals as :func:`perform_agent_create`
    with ONE difference, the
    instance phase: the new instance is bound to ``persona_id`` itself, so no
    persona and no profile are minted (owner 2026-11-19, row
    ``RT-PLACING-A-SHIPPED-AGENT-MAKES-A-SECOND-ONE``: "it should create an agent
    instance, not a duplicate copy of the profile and persona"). ``persona_id``
    stays the reply's agent and the placed actor's. ``source_instance_id`` is not
    a place param: a seat starts from its agent, not from another seat.

    A retry resumes only its own placement. A different key cannot re-bind
    an existing seat.

    ``requested_by`` is who asked for the seat, stamped as the new instance's
    ``spawned_by``: ``operator`` for the RPC door (the
    stamp it always wrote), the asking agent instance for the agent tool
    (``chat_start.staff``, RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE).

    ``without_chat`` makes no chat root and answers ``default_chat_session_id: null``: the caller moves a saved chat
    onto the seat next, which would leave the made one empty in the history for ever.
    """

    return AgentPlace(
        params, updated_by=updated_by, persona=persona, authority=authority, requested_by=requested_by,
        agents_own=agents_own,
    ).run()


def place_agent_seat(
    params: dict[str, Any],
    *,
    updated_by: str = "operator",
    persona: Any | None = None,
    requested_by: str = "operator",
    authority: Any | None = None,
) -> AgentCreateOutcome:
    """The place sequence as a STEP of something already decided, not a call: the first send's seat, staffing
    (from ``open_chat`` and the ``agent_add_instance`` tool) and an edit's copy
    (03-transport-and-wire.md § The authority a guarded feature takes). Everything :func:`perform_agent_place`
    does except the call check; its callers are pinned by ``test_call_authority``. *authority* is the outer call's
    (an edit's copy has one) and is kept for the placement's scope and review checks; a runtime step has none.
    """

    return AgentPlace(
        params, updated_by=updated_by, persona=persona, authority=authority, requested_by=requested_by, call=False,
    ).run()


#: On the record of a profile's own agent: the key of the press that picked the profile.
_PICKED_BY = "picked_by"

#: An unreadable seat's cure, same key FIRST: the receipt stays open.
_MISSING_INSTANCE_NEXT = (
    "this idempotency_key's receipt names a persona instance that cannot be read; restore that instance and retry "
    "with the SAME idempotency_key, or retire it and retry the gesture with a NEW idempotency_key"
)


def _ms(since: float) -> int:
    return int((time.monotonic() - since) * 1000)


class AgentCreate:
    """One ``perform_agent_create`` call, as the steps its modules hold.

    ``METHOD``, the two flags and :meth:`new_instance` are the only things
    :class:`AgentPlace` changes: creating mints the agent's own identity,
    placing does not.
    """

    #: The verb this sequence answers for: the backstop's method name.
    METHOD: str = "runtime.agent.create"
    #: Whether this verb makes a NEW agent, which its maker must name: no name
    #: is refused ``agent_name_required`` and an agent's name ``agent_name_taken``
    #: (review w1118a.41 D8). Placing names a seat, not an agent.
    NAMES_A_NEW_AGENT: bool = True
    #: Whether the seat is optional: a create with no ``workspace_id`` makes an
    #: UNSEATED agent (row ``RT-ONE-CREATE-VERB-MAKES-AN-AGENT-WITH-OR-WITHOUT-A-WORKSPACE``).
    #: Placing IS a seat, so a place still requires one.
    SEAT_OPTIONAL: bool = True

    def __init__(
        self, params: dict[str, Any], *, updated_by: str, persona: Any, authority: Any, requested_by: str = "operator",
        call: bool = True, agents_own: bool = False,
    ) -> None:
        self.params = params
        self.updated_by = updated_by
        self.persona = persona
        self.authority = authority
        #: Whether this run is a CALL (its authority is checked first) or a step (:func:`place_agent_seat`).
        self.call = call
        #: Whether an agent asks: what it may do is judged by this computer's account, not by its chat's.
        self.agents_own = agents_own or not call
        # The identity a receipt and its recovery are keyed by: the authority's caller, or this install itself for a
        # runtime step that carries none (what the place step always ran as).
        self.caller = getattr(authority, "caller", None) or STDIO_OWNER
        self.requested_by = requested_by
        self.office: Any = None

    def run(self) -> AgentCreateOutcome:
        """authorize -> parse -> workspace -> reserve -> resume or mint -> finish."""

        refusal = refuse_unauthorized(self.authority, method=self.METHOD) if self.call else None
        if refusal is not None:
            return refusal
        started = time.monotonic()
        request = parse_request(
            self.params, persona=self.persona,
            seat_optional=self.SEAT_OPTIONAL, names_a_new_agent=self.NAMES_A_NEW_AGENT,
        )
        if isinstance(request, AgentCreateOutcome):
            return request
        installation = install_id()
        if "install_id" in self.params and (not installation or self.params["install_id"] != installation):
            return refused(ERR_CONFLICT, "Installation changed.", {"reason": "installation_changed", "rolled_back": True})
        self.started = started
        self.request = replace(request, install_id=installation)
        refusal = self.open_office()
        if refusal is not None:
            return refusal
        try:
            self.authorize_access()
        except AgentEditRefused as exc:
            return refused(exc.code, exc, {**exc.data, "rolled_back": True})
        outcome = self.reserve()
        if request.request_id and outcome.result is not None:
            outcome.result.update(request_id=request.request_id, install_id=installation, realm_id=self.request.realm_id)
        return outcome

    def authorize_access(self) -> None:
        from agent_runtime.agent_actions import authorize_action_ids

        request = self.request
        reason = authorize_action_ids("copy", request.persona_id, request.source_instance_id,
                                      authority=self.authority,
                                      client_scope=None if self.agents_own else request.client_scope)
        if reason:
            code = ERR_NOT_FOUND if reason in {"persona_not_found", "instance_not_found", "profile_missing"} else ERR_CONFLICT
            raise AgentEditRefused(reason, code)

    def authorize(self, *, resume: bool = False) -> None:
        self.authorize_access()

    def open_office(self) -> AgentCreateOutcome | None:
        """The office store a seated create writes, refused when its workspace is
        unknown; an unseated create opens no office surface and has none to find."""

        from agent_runtime.office import OfficeStore
        from agent_runtime.store import WorkspaceStore

        request = self.request
        if not request.seated:
            return None
        self.office = OfficeStore()
        refusal = refuse_unknown_workspace(self.office, request)
        if refusal:
            return refusal
        workspace = WorkspaceStore().get(request.workspace_id)
        if workspace.archived or workspace.id != request.workspace_id:
            return refused(ERR_NOT_FOUND, "Workspace unavailable.", {"reason": "workspace_not_found", "rolled_back": True})
        if request.realm_id is not None and workspace.realm_id != request.realm_id:
            return refused(ERR_CONFLICT, "Workspace realm changed.", {"reason": "workspace_realm_mismatch", "rolled_back": True})
        self.request = replace(request, realm_id=workspace.realm_id)
        # A step the operator's own act already decided goes on: the first message's seat, an edit's copy.
        # MUTATION: ask it too and test_an_add_where_you_may_only_read's first message finds no agent to answer it.
        if not self.call and self.requested_by == "operator":
            return None
        # An agent's own add is judged by this computer's account, which publishes it, whoever's chat asked.
        # MUTATION: name the chat's and test_an_agents_own_add's agent, asked in another account's chat, is seated.
        return refuse_only_read(workspace.realm_id, workspace.id, scope=None if self.agents_own else request.client_scope)

    def intent(self) -> str:
        """What the press asked and who asked it: the same key with anything else here is refused."""

        request = self.request
        return digest_of([
            self.METHOD, self.requested_by, request.install_id, request.client_scope,
            [getattr(self.caller, name, None) for name in (
                "kind", "device_id", "peer_install_id", "computer_id", "machine_id", "namespace",
            )],
            request.persona_id, request.source_instance_id, request.display_name,
            request.workspace_id, request.realm_id, request.placement_id, request.position, request.folder,
            *(["without_chat"] if request.without_chat else []),
        ])

    def reserve(self) -> AgentCreateOutcome:
        """The rest of the sequence, holding the key's receipt: its recorded answer, or the making."""

        request = self.request
        try:
            with reserve_agent_create(request.idempotency_key) as receipt:
                if receipt.record is not None and receipt.record["intent"] != self.intent():
                    raise AgentCreateReservationError(
                        "idempotency_conflict", "idempotency_key was already used for a different request")
                if receipt.result is not None:
                    answer = _reply(receipt.result) if request.seated else receipt.result
                    return AgentCreateOutcome(result={**answer, "idempotent_replay": True})
                with placement_lock(request.persona_instance_id if request.seated else None):
                    return self.make(receipt)
        except AgentCreateReservationError as exc:
            return refuse_reservation(exc)

    def make(self, receipt: Any) -> AgentCreateOutcome:
        request, fresh = self.request, receipt.record is None
        # The agent this press makes; a place makes none.
        identity = self.new_identity(request)
        self.persona_id = identity[0] if identity else request.persona_id
        try:
            if fresh:
                refusal = self.refuse_or_open(receipt, identity)
                if refusal is not None:
                    return refusal
            self.request = replace(request, session_id=receipt.record["session_id"])
            made = self.make_seated(fresh) if request.seated else self.make_template()
        except AgentEditRefused as exc:
            return refused(exc.code, exc, {**exc.data, "rolled_back": fresh})
        except tuple(MINT_FAULTS) as exc:
            standing = self.anything_made()
            if not standing:
                receipt.discard()
            return refuse_mint(exc, placement_id=request.placement_id, rolled_back=not standing)
        except (OSError, KeyError):
            return self.interrupted(receipt)
        if isinstance(made, AgentCreateOutcome):
            return made
        receipt.finish(made)
        return AgentCreateOutcome(result={**made, "idempotent_replay": False})

    def new_identity(self, request: Any) -> tuple[str, str] | None:
        return planned_identity(request.placement_id, request.idempotency_key)

    def refuse_or_open(self, receipt: Any, identity: tuple[str, str] | None) -> AgentCreateOutcome | None:
        """Every refusal a new press can get while nothing is made; then its receipt."""

        request = self.request
        self.authorize()
        refusal = refuse_standing(self.office, request, receipt, identity=identity)
        if refusal is None and request.seated:
            refusal = try_desk(self.office, request, persona_id=self.persona_id, updated_by=self.updated_by)
        if refusal is None:
            seat = request.persona_instance_id if request.seated else None
            receipt.open(intent=self.intent(), instance_id=seat,
                         session_id=persona_chat_session_id_for(seat) if seat and not request.without_chat else None)
        return refusal

    def make_seated(self, fresh: bool) -> dict[str, Any] | AgentCreateOutcome:
        """The seat and its desk, each made only when it does not stand yet."""

        from agent_runtime.agents import persona_profiles

        request, instance, instance_ms = self.request, None, 0
        if not fresh:
            try:
                instance = standing_instance(request)
            except Exception as exc:
                return refused(ERR_NOT_FOUND, f"reserved instance is gone: {exc}", {
                    "reason": "reserved_instance_missing", "persona_instance_id": request.persona_instance_id,
                    "phase": PHASE_INSTANCE, "rolled_back": False, "next_expected": _MISSING_INSTANCE_NEXT,
                })
            if instance is not None and (instance.persona_id, instance.workspace_id) != (self.persona_id, request.workspace_id):
                return refused(ERR_CONFLICT, "This agent was moved since it was made.", {
                    "reason": "placement_conflict", "phase": PHASE_INSTANCE, "rolled_back": False,
                    "persona_instance_id": instance.id,
                })
            # Only a press whose desk already stands may finish on the review its own seat made stale.
            self.authorize(resume=instance is not None and standing_actor(self.office, request, instance) is not None)
        if instance is None:
            instance, instance_ms = mint_seated(request, self.new_instance, requested_by=self.requested_by)
        placing = time.monotonic()
        # The instance holds no profile: its persona's is the seat's and the reply's.
        profile = persona_profiles().get(instance.persona_id)
        actor = place(self.office, request, instance, profile=profile, updated_by=self.updated_by)
        if isinstance(actor, AgentCreateOutcome):
            return actor
        return seated_result(request, instance, actor, profile=profile, phases={
            "instance_ms": instance_ms, "placement_ms": _ms(placing), "total_ms": _ms(self.started),
        })

    def make_template(self) -> dict[str, Any]:
        started = time.monotonic()
        agent = mint_template(self.request)
        return unseated_result(self.request, agent, phases={"agent_ms": _ms(started), "total_ms": _ms(self.started)})

    def anything_made(self) -> bool:
        from agent_runtime.agents import agent_path, persona_instance_path

        return (self.NAMES_A_NEW_AGENT and agent_path(self.persona_id).exists()) or (
            self.request.seated and persona_instance_path(self.request.persona_instance_id).exists())

    def interrupted(self, receipt: Any) -> AgentCreateOutcome:
        request = self.request
        return refused(ERR_HANDLER_FAILED, "Creation interrupted. Retry the same key.", {
            "reason": "reservation_corrupt", "phase": PHASE_INSTANCE, "rolled_back": False,
            "persona_id": self.persona_id, "placement_id": request.placement_id or None,
            "persona_instance_id": request.persona_instance_id if request.seated else None,
            "default_chat_session_id": (receipt.record or {}).get("session_id"),
        })

    def new_instance(self, store: Any, request: Any) -> Any:
        """A NEW agent: its own persona and profile, then its first instance,
        seated in the create's workspace (``TASK-INDEPENDENT-AGENT-CREATION``,
        2026-11-18). Only a fresh key mints, so a same-key retry never meets its
        own agent's name here."""

        return mint_new_agent(
            store,
            source_persona_id=request.persona_id,
            source_instance_id=request.source_instance_id,
            session_id=request.session_id,
            placement_id=request.placement_id,
            display_name=request.display_name,
            workspace_id=request.workspace_id,
            realm_id=request.realm_id,
            client_scope=request.client_scope,
        )


class AgentFromProfile(AgentCreate):
    """A create whose source is a Hermes profile no agent runs on: that profile becomes the agent, its memory and
    settings with it, never a copy of it (owner 2026-12-31). ``persona`` is the agent it would be."""

    def new_identity(self, request: Any) -> None:
        return None

    def authorize_access(self) -> None:
        """The caller's half of a create's check: no stored agent is copied, so there is none to ask about."""

        from agent_runtime.agent_actions import require_access

        require_access(self.METHOD, self.authority, self.params)

    def new_instance(self, store: Any, request: Any) -> Any:
        self.save_agent()
        return add_instance(
            store, session_id=request.session_id, persona_id=request.persona_id, placement_id=request.placement_id,
            display_name=request.display_name, workspace_id=request.workspace_id, realm_id=request.realm_id,
            client_scope=request.client_scope,
        )

    def make_template(self) -> dict[str, Any]:
        started = time.monotonic()
        agent = self.save_agent()
        return unseated_result(self.request, agent, phases={"agent_ms": _ms(started), "total_ms": _ms(self.started)})

    def save_agent(self) -> AgentPersona:
        """The profile's agent under the name given; the one an earlier try of this press saved stands."""

        from agent_runtime.agent_lifecycle.agent_duplicate import AGENT_NAME_LOCK

        with agent_create_lock(AGENT_NAME_LOCK):
            standing = _picked_profile(self.params)
            if standing is None:
                raise AgentEditRefused("placement_conflict")
            if standing.readiness:
                return standing
            if name_is_taken(self.request.display_name):
                raise AgentCreateNameTaken(self.request.display_name)
            return AgentStore().save(replace(
                standing, display_name=self.request.display_name, readiness={_PICKED_BY: _press_key(self.params)}))


class AgentPlace(AgentCreate):
    """One ``perform_agent_place`` call: :class:`AgentCreate`'s steps, minus the identity."""

    METHOD = "runtime.agent.place"
    NAMES_A_NEW_AGENT = False
    SEAT_OPTIONAL = False

    def new_identity(self, request: Any) -> None:
        return None

    def authorize_access(self) -> None:
        from agent_runtime.agent_actions import authorize_placement

        authorize_placement(self.params, authority=self.authority, live_only=True, step=not self.call)

    def authorize(self, *, resume: bool = False) -> None:
        from agent_runtime.agent_actions import authorize_placement

        authorize_placement(self.params, authority=self.authority, resume=resume, step=not self.call)

    def new_instance(self, store: Any, request: Any) -> Any:
        """One more instance of the EXISTING agent ``request.persona_id``, wearing its
        seat name: an explicit name numbered when another placed seat wears it (the
        default is numbered already, by ``distinct_default_display_name``)."""

        return add_instance(
            store,
            session_id=request.session_id,
            persona_id=request.persona_id,
            placement_id=request.placement_id,
            display_name=(
                placed_seat_display_name(request.display_name, request.persona_id, request.persona_instance_id)
                or request.default_display_name
            ),
            workspace_id=request.workspace_id,
            realm_id=request.realm_id,
            client_scope=request.client_scope,
            without_chat=request.without_chat,
        )
