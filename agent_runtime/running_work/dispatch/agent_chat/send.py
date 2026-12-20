"""``agent_chat_send`` — validate, target, envelope, then dispatch: the request is sent at once."""

from __future__ import annotations

from collections.abc import Callable

from agent_runtime.running_work.dispatch import relay_policy
from agent_runtime.running_work.dispatch.dispatch_session_policy import coerce_optional_flag

from agent_runtime.running_work.dispatch.agent_chat.detached import _async_delivery_available, _dispatch_detached, _persona_of_chat_root
from agent_runtime.running_work.dispatch.agent_chat.lane import _instance_handle, refusal_json, scope_off
from agent_runtime.running_work.dispatch.agent_chat.schemas import _MESSAGE_LIMIT

__layer__ = "lanes"


def agent_chat_send(
    *,
    target,
    message,
    session_id=None,
    clarify_token=None,
    new_session=None,
    title=None,
    max_seconds=None,
    notify_operator=None,
    requested_by_session=None,
):
    """Send *message* to another agent — the contract is in ``tools/agent_chat_tool.py``'s
    docstring; the phases are :class:`Send`."""
    return Send(
        target=target,
        message=message,
        session_id=session_id,
        clarify_token=clarify_token,
        new_session=new_session,
        title=title,
        max_seconds=max_seconds,
        notify_operator=notify_operator,
        requested_by_session=requested_by_session,
    ).run()


class Send:
    """``agent_chat_send`` as phases: ``validate -> target -> envelope -> remote ->
    local_target -> admit -> budget`` each answer a refusal or ``None``; then
    ``dispatch`` records the request and returns its handle at once.

    Every agent request is sent at once (owner 2026-12-04: "it should just send it right
    away no wait needed, remove the wait feature for now"). The target's turn runs on its
    own serve — here as ``native.run_turn``, on a paired machine through
    ``_run_remote_dispatch`` — and its answer arrives later as its own message; nothing
    here hosts the target's turn on the sender's thread.
    """

    def __init__(
        self,
        *,
        target,
        message,
        session_id,
        clarify_token,
        new_session,
        title,
        max_seconds,
        notify_operator,
        requested_by_session,
    ) -> None:
        self.persona_id = str(target or "").strip()
        self.message = (message or "").strip()
        self.resolved_session_id = (str(session_id).strip() or None) if session_id else None
        self.resolved_clarify_token = (str(clarify_token).strip() or None) if clarify_token else None
        # TRI-STATE, not a bool: True = fresh thread, False = continue the target's
        # current default thread, UNSET = let agent_runtime.mission_chat.dispatch_session_policy
        # decide (default: one fresh thread per dispatched task). `bool()` here would
        # collapse "unset" into an explicit "sticky" and silently pin every caller to
        # the old mega-thread behavior.
        self.new_session = coerce_optional_flag(new_session)
        self.resolved_title = (str(title).strip() or None) if title else None
        self.max_seconds, self.notify_operator = max_seconds, notify_operator
        self.requested_by_session = requested_by_session

    def run(self) -> str:
        refusal = (
            self.validate()
            or self.target()
            or self.envelope()
            or self.remote()
            or self.local_target()
            or self.admit()
            or self.budget()
        )
        if refusal is not None:
            return refusal
        return self.dispatch()

    def validate(self) -> str | None:
        """The request's own bounds and contradictions — :data:`_REQUEST_REFUSALS`, in order."""
        for refused, refusal in _REQUEST_REFUSALS:
            if refused(self):
                return refusal(self)
        return None

    def target(self):
        """Where the request goes, by the one route (``agent_runtime.running_work.dispatch.agent_request_route``), before any work.

        A bare name stays on this machine (``local_target`` resolves it); an address is here or a paired
        machine of this account; anything else refuses with its typed reason and nothing is dialled.
        """
        from agent_runtime.running_work.dispatch.agent_request_route import PeerTarget, RouteRefusal, route

        routed = route(self.persona_id)
        if isinstance(routed, RouteRefusal):
            extra = {"candidates": list(routed.candidates)} if routed.candidates else {}
            return refusal_json(routed.message, error_kind=routed.reason, target=self.persona_id, **extra)
        if isinstance(routed, PeerTarget):
            self.persona_id, self.remote_target = routed.address, routed
        else:
            self.persona_id, self.remote_target = routed.name, None
        return None

    def envelope(self):
        """The relay envelope for THIS send: the chain it travels on and the turn that sent it."""
        # Depth and cycle are decided downstream by ``evaluate_relay`` at the handler's
        # canonical persona chokepoint, and they read the CHAIN, not the clock; this
        # send only carries it.
        self.chain = relay_policy.RELAY_CHAIN.get()
        self.parent_turn_id = relay_policy.RELAY_PARENT_TURN.get()
        self.notify = coerce_optional_flag(self.notify_operator) is True
        self.sender_session = str(self.requested_by_session or "").strip()

    def remote(self):
        """A clarify token sent to a paired machine must be one that machine's reply to THIS sender
        carried, from THIS target (plan D6): else it refuses before any dial. The far serve then
        takes it only from the peer whose turn asked (``chat_turn.peer_clarify_token``)."""
        if self.remote_target is None or not self.resolved_clarify_token:
            return None
        from agent_runtime.running_work.dispatch.dispatch_store import dispatch_that_asked

        asked = dispatch_that_asked(self.sender_session, self.resolved_clarify_token)
        # MUTATION: pass every token here and
        # test_a_far_question_is_answered_by_its_token_only_to_the_agent_that_asked reddens.
        if asked is None or asked.get("target_address") != self.remote_target.address:
            return refusal_json(
                f"that clarify_token was not asked by {self.persona_id}; send it to the agent whose "
                "reply carried it, or answer by session_id. Nothing was sent.",
                error_kind="clarify_token_other_target",
                target=self.persona_id,
            )
        return None

    def local_target(self):
        """A local target must address a teammate NOW, not fail in the background (``addressing``):
        the name is resolved to a handle, then the turn's own target resolver judges it."""
        if self.remote_target is not None:
            return None
        from agent_runtime.running_work.dispatch.agent_chat.addressing import admit_send, resolve_send_target

        self.persona_id, refusal = resolve_send_target(self.persona_id, requested_by_session=self.requested_by_session)
        if refusal is not None:
            return refusal
        # MUTATION: return None here and test_a_send_to_the_sender_itself_is_refused_now reddens.
        return admit_send(
            self.persona_id,
            instance_id=_instance_handle(self.persona_id),
            session_id=self.resolved_session_id,
            clarify_token=self.resolved_clarify_token,
            requested_by_session=self.requested_by_session,
            chain=self.chain,
        )

    def admit(self):
        """The three preconditions the promise "their answer arrives as its own message" needs,
        checked before any work starts — the failure a send must never have is "it ran and
        nobody was told"."""
        persona_id, sender_session = self.persona_id, self.sender_session
        if not sender_session:
            # With no caller session there is nowhere to deliver the answer.
            return _undeliverable(persona_id, "this lane has no chat session to deliver their answer into")
        if not _async_delivery_available():
            # The capability contract, bound per request by the mission-chat handler: True
            # only for a serve-hosted turn whose delivery drain is running. A cold one-shot
            # ends with its turn, so nothing would be left to receive the answer or to
            # settle the dispatch row.
            return _undeliverable(
                persona_id,
                "this lane ends when this turn ends, so nothing would be left to receive their "
                "answer or to record what happened to the work",
            )
        # The delivery drain addresses its forged turn by resolving this root to a persona
        # (``_persona_of_chat_root`` is the drain's own resolver); a root it cannot resolve
        # would drop the answer AFTER the target did the work, so it refuses here.
        sender_persona = _persona_of_chat_root(sender_session)
        if not sender_persona:
            return _undeliverable(persona_id, "this session is not an agent's chat thread their answer could be delivered into")
        self.sender_persona = sender_persona
        return None

    def budget(self):
        """The target turn's wall budget: the dispatch budget, minted when its turn starts.

        RELAY RULING (operator-approved 2026-08-03): a dispatch is a NEW CHAIN ROOT with
        its own deadline, and the chain is still forwarded — a dispatched hop buys time,
        never reach. No deadline is minted here: the supervisor mints it when the turn
        actually starts (``agent_chat_dispatch.native.run_turn``), so a dispatch queued
        behind the concurrency cap does not burn its budget sitting in a queue.
        """
        from agent_runtime.store import resolve_mission_chat_dispatch_max_seconds

        try:
            stated = float(self.max_seconds) if self.max_seconds is not None else None
        except (TypeError, ValueError):
            stated = None
        self.wall_budget = float(resolve_mission_chat_dispatch_max_seconds(stated))

    def dispatch(self):
        """Record the request, hand its turn to the dispatch supervisor and return the handle."""
        source_token = str(self.requested_by_session or "").strip()
        requested_by = f"agent:{source_token[:120]}" if source_token else "agent-chat-relay"
        # Instance targeting: a personainst_* handle addresses THAT instance (a persona may
        # have more than one live instance); a bare persona id forwards no handle → the
        # persona's canonical primary. A target on a paired machine forwards NO local
        # handle: its instance id is the far serve's, split by its own rule
        # (`chat_turn.lower_peer_chat`).
        target_instance_id = (
            None
            if self.remote_target is not None
            # MUTATION: forward ``self.persona_id`` when it looks like a handle (the raw "@…") and
            # test_an_at_handle_is_forwarded_as_the_clean_instance_id reddens.
            else _instance_handle(self.persona_id)
        )
        # The turn runs later on another thread, so it takes a plain spec rather than
        # this send's context: the spec is that turn's whole input.
        return _dispatch_detached(
            spec={
                "persona_id": self.persona_id,
                "persona_instance_id": target_instance_id,
                "session_id": self.resolved_session_id,
                # Clarify continuity: the handler resolves this token to the thread the
                # question was asked in; forwarded verbatim (the handler resolves it from the journal).
                "clarify_token": self.resolved_clarify_token,
                # Forwarded UNCOERCED (None stays None) so the handler's policy resolver
                # can tell "the caller said nothing" from "the caller said continue".
                "new_session": self.new_session,
                "title": self.resolved_title,
                "message": self.message,
                "intent_hint": "chat",
                "requested_by": requested_by,
                "requested_by_session": source_token or None,
                "relay_chain": list(self.chain),
                "max_seconds": self.wall_budget,
            },
            persona_id=self.persona_id,
            target_instance_id=target_instance_id,
            sender_session=self.sender_session,
            sender_persona=self.sender_persona,
            message=self.message,
            title=self.resolved_title,
            notify_operator=self.notify,
            chain=self.chain,
            wall_budget=self.wall_budget,
            remote_target=self.remote_target,
            parent_turn_id=self.parent_turn_id,
        )


def _undeliverable(persona_id: str, why: str) -> str:
    """The refusal when this lane cannot take the answer back: nothing was sent."""
    return refusal_json(
        f"agent_chat_send cannot send from here: {why}. Nothing was sent. Finish your own reply "
        "and ask the operator to message them directly.",
        error_kind="async_delivery_unavailable",
        target_persona=persona_id,
    )


#: The request's own bounds and contradictions, refused in THIS order before
#: anything looks at the target — each is a (refused, refusal) pair over a
#: :class:`Send`, and each has a named test in ``test_agent_chat_tool.py``.
_REQUEST_REFUSALS: tuple[tuple[Callable[[Send], bool], Callable[[Send], str]], ...] = (
    (
        lambda send: scope_off(),
        lambda send: refusal_json(
            "agent_chat_send is disabled on this runtime (HERMES_AGENT_CHAT_SCOPE=off). "
            "Tell the operator instead of retrying."
        ),
    ),
    (
        lambda send: not send.persona_id,
        lambda send: refusal_json("agent_chat_send requires a target."),
    ),
    (
        lambda send: not send.message,
        lambda send: refusal_json("agent_chat_send requires a non-empty message."),
    ),
    (
        lambda send: len(send.message) > _MESSAGE_LIMIT,
        lambda send: refusal_json(
            f"message exceeds the {_MESSAGE_LIMIT}-character relay limit; send a briefing, not a dump."
        ),
    ),
    # Contradictory: new_session asks for a fresh thread; session_id names an
    # existing one. Refuse rather than silently picking one — the caller must
    # decide which thread they mean.
    (
        lambda send: send.new_session is True and bool(send.resolved_session_id),
        lambda send: refusal_json(
            "agent_chat_send: new_session=true and session_id are contradictory — omit session_id "
            "to start a fresh thread, or drop new_session to continue that specific thread.",
            error_kind="contradictory_thread_target",
        ),
    ),
    # The symmetric contradiction, and the ONE clarify case with no correct
    # reading: a clarify token means "put this answer where the question
    # was", new_session=true means "put it somewhere new". A stale
    # session_id alongside a token is NOT this — the token deliberately wins
    # that one downstream, because getting session_id wrong is exactly the
    # failure the token exists to absorb.
    (
        lambda send: send.new_session is True and bool(send.resolved_clarify_token),
        lambda send: refusal_json(
            "agent_chat_send: new_session=true and clarify_token are contradictory — a clarify "
            "answer belongs in the thread its question was asked in. Drop new_session to answer "
            "them, or drop clarify_token to dispatch something new.",
            error_kind="contradictory_thread_target",
        ),
    ),
)
