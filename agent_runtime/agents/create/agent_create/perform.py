"""``perform_agent_create`` — the ONE create sequence (``runtime.agent.create``,
UC-H1; the argv ``harness agent create`` was deleted 2026-10-02), and
``perform_agent_place`` beside it, as :class:`AgentCreate`'s short run of named
steps; each step lives in its own module of this package:

``gates`` (authorize, parse, workspace, reservation fault) -> ``reserve`` ->
``resume.RESUME_ACTIONS`` for a receipt already on disk, else ``mint`` ->
``finish`` (place, reply, skills, ``done``; or the unseated answer).
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from agent_runtime.agents.create.agent_create import recovery
from agent_runtime.agents.create.agent_create.outcome import ERR_CONFLICT, ERR_NOT_FOUND, AgentCreateOutcome, refused
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused
from agent_runtime.agents.identity.targets import ExactInstances, install_id
from agent_runtime.agents.create.agent_create.display_name import placed_seat_display_name
from agent_runtime.agents.create.agent_create.attempt import CreateAttempt, MintedAgent, SeatedMint
from agent_runtime.agents.create.agent_create.finish import finish_seated, finish_unseated
from agent_runtime.agents.create.agent_create.gates import parse_request, refuse_reservation, refuse_unauthorized, refuse_unknown_workspace
from agent_runtime.agents.create.agent_create.mint import mint_new_agent, mint_seated, mint_template
from agent_runtime.agents.create.agent_create.resume import RESUME_ACTIONS
from agent_runtime.chats import add_instance
from agent_runtime.vocabulary import STDIO_OWNER

__layer__ = "lanes"


def perform_agent_create(
    params: dict[str, Any],
    *,
    updated_by: str = "operator",
    persona: Any | None = None,
    authority: Any,
) -> AgentCreateOutcome:
    """ONE call places an agent: roster row, chat root and placement together.

    Name the source persona and new agent, and provide one retry key:
    ``request_id`` with ``install_id``, or ``idempotency_key``. A workspace
    requests a seat. Without one, only the independent template is made.

    ``position`` ABSENT means the client did not aim, and the layout policy
    chooses the slot (D2 — :func:`placement_position_policy`, which documents
    where that read sits relative to ``office_lock``). Present, it is taken
    verbatim, exactly as it always was.

    ``skills`` ABSENT leaves the new instance's ``skill_overrides`` at ``None``
    (inherit the persona's, live). A list assigns it at the INSTANCE tier after
    the placement, behind two gates: every canonical id is installed and proven
    hash-equal to the repo package, and every id must resolve. See
    :func:`run_skills_phase` — including why a refusal there keeps the agent.

    Result::

        {persona_instance_id, persona_id, placement_id, display_name,
         default_chat_session_id, actor_key, revision, workspace_id,
         position: [x, y], actor: {...},
         skills: {assigned: [...], inherited: bool,
                  installed: [{skill, changed, installed_hash}]},
         actor_fresh: bool, skills_fresh: bool,
         phases: {instance_ms, placement_ms, skills_ms, total_ms},
         idempotent_replay}

    ``position`` is what was WRITTEN and ``actor`` is the row as STORED, in the
    same shape ``runtime.office.get`` renders. ``skills`` is what was assigned
    and what the install actually did. All of them are additive: an old client
    ignores them, and none of them moves ``RPC_CONTRACT_VERSION`` or the
    manifest's method list.

    On an ``idempotent_replay`` the actor is RE-READ rather than echoed from the
    receipt, so a client adopting it adopts the row as it is now
    (:func:`_reply`). ``actor_fresh`` is ``false`` when that re-read
    could not be made — the actor was archived, the surface is gone — and the
    recorded row is returned unchanged rather than fabricated.

    The ``skills`` block gets the SAME treatment (2026-09-02) and for the same
    reason: ``assigned`` mirrors ``PersonaInstance.skill_overrides``, which
    ``update_profile`` mutates, and ``installed[].installed_hash`` names bytes a
    later install displaces. Those two are re-read on a replay;
    ``inherited`` — a statement about the REQUEST — is not. ``skills_fresh``
    is the valve, present on every reply that carries a block and ``false``
    when the instance row could not be read.

    ``persona`` is the CLI's richer pre-resolved persona object, threaded to
    :func:`normalize_agent_create` so the argv lane's naming behaviour is
    preserved byte-for-byte; the RPC lane has no such object and passes ``None``.

    ``authority`` is the authorization BACKSTOP (Stage A6, plan H-H13; option A,
    ``call-authorization-option-a.md``): the serve's ``AuthorizedCaller``, minted by the serve's dispatch or the
    CLI entry and asked again here, so the verb cannot be reached by a caller the policy refuses even from a lane
    that forgot to ask. It is required: no authority, no create.

    Why one call and not two
    ------------------------
    The two-call flow awaits ``persona.instance.create`` on the argv lane and
    then, ≥600 ms later, flushes ``runtime.office.upsert`` on another. Two
    transports, two independent failures, no join — and BOTH half-states are
    reachable: an instance whose placement never lands (R#37), and a placement
    naming an instance the runtime never minted, which the office store accepts
    because it validates payload shape, not instance existence.
    Here the two writes happen inside one function milliseconds apart, so the
    stream producer's 200 ms settle joins them into one batch by construction
    rather than by luck.

    The durable ORDER is instance-first, and that is not arbitrary. A placement
    written first would BE the second half-state for as long as the mint took,
    and the launcher's codec refuses on principle to derive a binding for an
    actor that has none — so a crash there leaves an actor nothing can ever
    thread. Instance-first's failure mode is a roster row with no desk, which is
    both visible and retireable, and which the compensation below removes.

    What it deliberately does NOT do
    --------------------------------
    It does not make the create foldable and it is not a speed change; the batch
    carries exactly the events the two-call flow carries, which is what lets it
    inherit D3's foldable ``persona_instance`` create for free instead of
    colliding with it. It also does not move naming authority: the client names
    the new agent (decision D-A1). A create with no ``display_name`` is refused
    ``agent_name_required`` and one named like any agent of the install
    ``agent_name_taken``, both ``rolled_back: true`` with nothing written — the
    runtime never invents a numbered name for an agent (review w1118a.41 D8).
    Only :func:`perform_agent_place` falls back to the seat label
    (:func:`honest_default_display_name`, numbered across the agent's placed
    instances: "Neko Mission Lead · 2").

    Every lock in the path is a cross-process FILE lock, so this is correct with
    or without a live ``harness serve`` beside it.

    Three recoverable phases
    ------------------------
    The reservation joins instance and placement writes. Only proven owned
    rows with a proven absent actor can be compensated. ``skills`` is deliberately NOT in
    that join (D4). It runs after both writes are durable and after the receipt
    reads ``placed``, and its refusals stamp ``rolled_back: false`` because the
    agent they refuse for is standing, correct and messageable — only its skill
    assignment is owed. The cure is the SAME idempotency key, which re-enters at
    the skills phase alone.
    """

    return AgentCreate(params, updated_by=updated_by, persona=persona, authority=authority).run()


def perform_agent_place(
    params: dict[str, Any],
    *,
    updated_by: str = "operator",
    persona: Any | None = None,
    authority: Any,
    requested_by: str = "operator",
) -> AgentCreateOutcome:
    """``runtime.agent.place``: put an EXISTING agent on a desk — one more instance of it.

    The same sequence, params, reply and refusals as :func:`perform_agent_create`
    (reserve -> instance -> placement -> skills), with ONE difference, the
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
    (``chats.sessions.staff``, RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE).
    """

    return AgentPlace(
        params, updated_by=updated_by, persona=persona, authority=authority, requested_by=requested_by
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
    (from ``open_chat`` and the ``agent_add_instance`` tool) and an edit's copy (plan
    ``call-authorization-option-a.md``, "Runtime steps that are not calls"). Everything :func:`perform_agent_place`
    does except the call check; its callers are pinned by ``test_call_authority``. *authority* is the outer call's
    (an edit's copy has one) and is kept for the placement's scope and review checks; a runtime step has none.
    """

    return AgentPlace(
        params, updated_by=updated_by, persona=persona, authority=authority, requested_by=requested_by, call=False,
    ).run()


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
        call: bool = True,
    ) -> None:
        self.params = params
        self.updated_by = updated_by
        self.persona = persona
        self.authority = authority
        #: Whether this run is a CALL (its authority is checked first) or a step (:func:`place_agent_seat`).
        self.call = call
        # The identity a receipt and its recovery are keyed by: the authority's caller, or this install itself for a
        # runtime step that carries none (what the place step always ran as).
        self.caller = getattr(authority, "caller", None) or STDIO_OWNER
        self.requested_by = requested_by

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
        attempt = CreateAttempt(
            request=replace(request, install_id=installation), started=started, updated_by=self.updated_by,
            requested_by=self.requested_by, exact=ExactInstances, authorize_skills=self.authorize,
        )
        refusal = self.open_office(attempt)
        if refusal is not None:
            return refusal
        self.request = attempt.request
        try:
            self.authorize_access()
        except AgentEditRefused as exc:
            return refused(exc.code, exc, {**exc.data, "rolled_back": True})
        result = self.reserve(attempt)
        if request.request_id and result.result is not None:
            result.result.update(request_id=request.request_id, install_id=installation, realm_id=attempt.request.realm_id)
        return result

    def authorize_access(self) -> None:
        from agent_runtime.agents.identity.actions import authorize_action_ids

        request = self.request
        reason = authorize_action_ids("copy", request.persona_id, request.source_instance_id,
                                      authority=self.authority, client_scope=request.client_scope)
        if reason:
            code = ERR_NOT_FOUND if reason in {"persona_not_found", "instance_not_found", "profile_missing"} else ERR_CONFLICT
            raise AgentEditRefused(reason, code)

    def authorize(self, *, resume: bool = False) -> None:
        self.authorize_access()

    def open_office(self, attempt: CreateAttempt) -> AgentCreateOutcome | None:
        """The office store a seated create writes, refused when its workspace is
        unknown; an unseated create opens no office surface and has none to find."""

        from agent_runtime.office import OfficeStore
        from agent_runtime.store import WorkspaceStore

        if not attempt.request.seated:
            return None
        attempt.store = OfficeStore()

        refusal = refuse_unknown_workspace(attempt.store, attempt.request)
        if refusal:
            return refusal
        workspace = WorkspaceStore().get(attempt.request.workspace_id)
        if workspace.archived or workspace.id != attempt.request.workspace_id:
            return refused(ERR_NOT_FOUND, "Workspace unavailable.", {"reason": "workspace_not_found", "rolled_back": True})
        if attempt.request.realm_id is not None and workspace.realm_id != attempt.request.realm_id:
            return refused(ERR_CONFLICT, "Workspace realm changed.", {"reason": "workspace_realm_mismatch", "rolled_back": True})
        attempt.request = replace(attempt.request, realm_id=workspace.realm_id)
        return None

    def reserve(self, attempt: CreateAttempt) -> AgentCreateOutcome:
        """The rest of the sequence, inside the key's reservation."""

        from agent_runtime.agents.create.agent_create_reservations import AgentCreateReservationError, reserve_agent_create

        request = attempt.request
        try:
            with reserve_agent_create(
                idempotency_key=request.idempotency_key,
                persona_id=request.persona_id,
                workspace_id=request.workspace_id,
                client_scope=request.client_scope,
            ) as reservation:
                attempt.reservation = reservation
                with recovery.placement_lock(request):
                    return self._run_reserved(attempt)
        except AgentCreateReservationError as exc:
            return refuse_reservation(exc)

    def _run_reserved(self, attempt: CreateAttempt) -> AgentCreateOutcome:
        """Validate the receipt and resume under both the request and placement locks."""
        reservation = attempt.reservation
        try:
            if reservation.record.is_new:
                self.authorize()
            refusal = recovery.admit(attempt, method=self.METHOD, caller=self.caller,
                                     independent=self.NAMES_A_NEW_AGENT)
            if refusal:
                return refusal
            if reservation.replayed and not recovery.terminal(reservation.record):
                self.authorize(resume=recovery.inserted(attempt))
            return self.resume_or_mint(attempt, reservation.record)
        except AgentEditRefused as exc:
            return refused(exc.code, exc, {**exc.data, "rolled_back": reservation.record.is_new})
        except (OSError, ValueError, KeyError):
            return recovery.uncertain(reservation.record)

    def resume_or_mint(self, attempt: CreateAttempt, record: Any) -> AgentCreateOutcome:
        """What the receipt on disk means (:data:`RESUME_ACTIONS`), or a fresh mint
        for a key with none; then the finish the mint's result names.

        An unknown state never reaches here: ``reserve_agent_create`` refuses it
        as ``reservation_corrupt``.
        """

        action = RESUME_ACTIONS.get(record.state)
        step = action(attempt, record) if action is not None else self.mint(attempt)
        if isinstance(step, AgentCreateOutcome):
            return step
        if isinstance(step, MintedAgent):
            return finish_unseated(attempt, step)
        return finish_seated(attempt, step)

    def mint(self, attempt: CreateAttempt) -> SeatedMint | MintedAgent | AgentCreateOutcome:
        """The first durable write: the seated instance, or the unseated template."""

        if not attempt.request.seated:
            return mint_template(attempt)
        return mint_seated(attempt, self.new_instance)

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
            reservation_owner=request.reservation_owner,
            placement_id=request.placement_id,
            display_name=request.display_name,
            workspace_id=request.workspace_id,
            realm_id=request.realm_id,
            client_scope=request.client_scope,
        )


class AgentPlace(AgentCreate):
    """One ``perform_agent_place`` call: :class:`AgentCreate`'s steps, minus the identity."""

    METHOD = "runtime.agent.place"
    NAMES_A_NEW_AGENT = False
    SEAT_OPTIONAL = False

    def authorize_access(self) -> None:
        from agent_runtime.agents.identity.edits.placement_check import authorize_placement

        authorize_placement(self.params, authority=self.authority, live_only=True, step=not self.call)

    def authorize(self, *, resume: bool = False) -> None:
        from agent_runtime.agents.identity.edits.placement_check import authorize_placement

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
        )
