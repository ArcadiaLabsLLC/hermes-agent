"""``agent_chat_send`` — validate, target, envelope, then dispatch: the request is sent at once."""

from __future__ import annotations

from collections.abc import Callable

from agent_runtime.running_work.dispatch import relay_policy
from agent_runtime.running_work.dispatch.dispatch_session_policy import coerce_optional_flag

from agent_runtime.running_work.dispatch.agent_chat.detached import _dispatch_detached, _persona_of_chat_root
from agent_runtime.running_work.dispatch.agent_chat.lane import _instance_handle, refusal_json, scope_off
from agent_runtime.running_work.dispatch.agent_chat.schemas import _MESSAGE_LIMIT
from agent_runtime.running_work.dispatch.owner_route import owner_route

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
    """``agent_chat_send`` as phases: ``validate -> target -> envelope -> local_target ->
    admit -> budget`` each answer a refusal or ``None``; then ``dispatch`` queues the
    request and returns its handle at once.

    Every agent request is sent at once (owner 2026-12-04: "it should just send it right
    away no wait needed, remove the wait feature for now"). The target's turn runs on its
    own serve — here on the chat send queue, on a paired machine through
    ``remote.start_far_request`` — and its answer arrives later as its own message; nothing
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
        self.chain = relay_policy.RELAY_CHAIN.get() or owner_route().chain_of_the_turn(
            str(self.requested_by_session or ""))
        self.parent_turn_id = relay_policy.RELAY_PARENT_TURN.get()
        self.notify = coerce_optional_flag(self.notify_operator) is True
        self.sender_session = str(self.requested_by_session or "").strip()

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
        """The preconditions the promise "their answer arrives as its own message" needs, checked
        before any work starts — the failure a send must never have is "it ran and nobody was told".
        The request and its reply are both queued sends, so they wait on disk for a serve that is not
        running; what must hold is a sender chat an agent owns, for the reply to land in."""
        persona_id, sender_session = self.persona_id, self.sender_session
        if not sender_session:
            # With no caller session there is nowhere to deliver the answer.
            return _undeliverable(persona_id, "this lane has no chat session to deliver their answer into")
        # The reply resolves this root to its agent (``_persona_of_chat_root`` is its own resolver); a root
        # it cannot resolve would drop the answer AFTER the target did the work, so it refuses here.
        if not _persona_of_chat_root(sender_session):
            return _undeliverable(persona_id, "this session is not an agent's chat thread their answer could be delivered into")
        return None

    def budget(self):
        """The target turn's wall budget: the dispatch budget, minted when its turn starts.

        RELAY RULING (operator-approved 2026-08-03): a dispatch is a NEW CHAIN ROOT with
        its own deadline, and the chain is still forwarded — a dispatched hop buys time,
        never reach. No deadline is minted here: the turn mints it from its budget when it
        actually starts (``turn_budget``), so a request waiting in the queue does not burn it.
        """
        from agent_runtime.runtime_config import resolve_mission_chat_dispatch_max_seconds

        try:
            stated = float(self.max_seconds) if self.max_seconds is not None else None
        except (TypeError, ValueError):
            stated = None
        self.wall_budget = float(resolve_mission_chat_dispatch_max_seconds(stated))

    def dispatch(self):
        """Queue the request on the target's chat (or call the paired install) and return the handle."""
        return _dispatch_detached(
            spec={
                "persona_id": self.persona_id,
                "session_id": self.resolved_session_id,
                # Clarify continuity: the token names the thread the question was asked in.
                "clarify_token": self.resolved_clarify_token,
                # Forwarded UNCOERCED (None stays None) so the thread policy can tell "the caller
                # said nothing" from "the caller said continue".
                "new_session": self.new_session,
                "title": self.resolved_title,
                "message": self.message,
                "max_seconds": self.wall_budget,
            },
            persona_id=self.persona_id,
            sender_session=self.sender_session,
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
