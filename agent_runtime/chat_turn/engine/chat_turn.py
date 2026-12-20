"""The chat-turn SERVICE behind ``runtime.chat.message`` / ``runtime.chat.steer``.

Gateway Stage 3. The remote write path's whole point: a paired device must be
able to send a chat turn, and chat is what the gateway is FOR (the chat-first
ruling). Stage 1 made that impossible by accident — it refused the entire argv
lane to devices, correctly, and mission-chat had no method lane to fall back to.
This module is that lane.

Why a method lane at all, when the plan's Stage 3 sketch said "RPC where methods
exist, argv otherwise — same union"
-----------------------------------------------------------------------------
Because the "otherwise" arm is closed. ``serve.py``'s device branch refuses
``{"argv": [...]}`` outright, and that refusal is load-bearing rather than
incidental: the tier gate lives on the method lane, so an argv lane open to
devices would make every tier declaration bypassable in one frame. Gating argv
instead would mean assigning a tier to every CLI verb in this repo and keeping
that map correct forever. So the union is not "RPC or argv" for a device; it is
RPC, and porting the two chat-turn verbs onto it is the direction
``archive/runtime-rpc-call-half.md`` already had. Scope is deliberately those
two verbs and not the argv surface.

One service, two doors — and the door is LOWER than usual
---------------------------------------------------------
``runtime.agent.retire``'s door calls ``perform_agent_retire``, the same
function the CLI calls. Mission-chat has no such function: its service IS
``persona_commands._cmd_mission_chat_message``, a handler that takes an
argparse namespace, and the one existing second door onto it
(``dispatch_delivery.deliver_via_mission_chat``) reaches it by BUILDING a
namespace. So this door lowers one step further and builds ARGV, which
``serve.py``'s worker then dispatches through the same argparse tree a local
send goes through.

That is a stronger no-divergence guarantee than a parallel Python call site,
not a weaker one: the RPC door and the argv door are not two doors onto one
service, they are one door with a typed, authorized, deduped front. A remote
turn and a local turn are the SAME execution — same handler, same lease, same
journal, same frames — and no future edit to the chat handler can move one
without moving the other. The argv is built as a LIST from validated typed
params; nothing a client sends can become a flag, because flags are literals
here and values are always the element after them.

The local stdio lane is untouched. The launcher's local session keeps lowering
argv exactly as it does today; nothing in this stage switches it.

Streaming, v1
-------------
The ack is NON-STREAMING and says only that the turn was accepted. The turn's
frames — deltas when ``stream`` is asked for, the final ``--json`` payload
always — ride the EXISTING per-request frame lane under the ``request_id`` this
ack returns, which is the same lane the local launcher already reads and the
same lane a remote read subscriber is already attached to. No second streaming
transport is invented, and none is needed: the socket lane has carried
per-request frames since it existed.

The ack cannot be the turn's reply, and that is forced rather than chosen.
``serve.py`` answers the method lane INLINE on the reader loop — its own comment
says the pool exists "for handlers that block — chat turns, streams" — so a
method that ran a turn would stall every other client on this serve for the
length of it. Accept-and-hand-off is the only shape the lane admits.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

from agent_runtime.chat_turn.engine.chat_sends import ChatMessageSend, ChatSend, ChatSteerSend, PeerChatSend
from agent_runtime.chat_turn.engine.operator_files import FILE_FLAG, OperatorFilesInvalid, store_files
from agent_runtime.chat_turn.engine.operator_images import IMAGE_FLAG, OperatorImagesInvalid, store_images
from typing import Any, Callable, Mapping

import agent_runtime.chat_turn.engine.turn_secrets as turn_secrets

from agent_runtime.chat_turn.engine.mission_chat_outcome import retry_fields
from agent_runtime.chat_turn.engine.chat_turn_reservations import STATE_ACCEPTED, STATE_ALLOCATING, ChatTurnReservationError, forget_chat_turn as _forget, reserve_chat_turn

from agent_runtime.chat_turn.engine.chat_observation_policy import chat_observation_guidance
from agent_runtime.chat_turn.engine.operator_message import MAX_MESSAGE_LENGTH

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: The two method names, spelled once so the manifest test, the serve wiring and
#: the handlers cannot drift.
CHAT_MESSAGE_METHOD = "runtime.chat.message"
CHAT_STEER_METHOD = "runtime.chat.steer"
#: Gateway Stage 7. The THIRD chat verb, and the only one whose provenance the
#: server derives from the connection rather than reading off params — see
#: :func:`lower_peer_chat`.
PEER_CHAT_EXECUTE_METHOD = "peer.agent_chat.execute"
#: D1.07. The peer verb that asks the install RUNNING a dispatch's turn to stop
#: it. Not a chat-turn verb (it ends in no :func:`perform_chat_turn`), so it is
#: not in :data:`CHAT_TURN_METHODS`.
PEER_CHAT_CANCEL_METHOD = "peer.agent_chat.cancel"
#: THE chat-turn vocabulary: every method whose handler ends in
#: :func:`perform_chat_turn`. Minted with the peer verb at gateway Stage 7 and
#: readerless until 2026-09-01, when it was given the reader the three constants
#: above already claim to serve ("spelled once so the manifest test, the serve
#: wiring and the handlers cannot drift").
#:
#: That claim was only half true. The manifest and tier assertions were written
#: PER VERB and in two different files — ``test_serve_rpc_chat_turn`` names the
#: first two, ``test_peer_chat_execute`` names the third — so a fourth chat verb
#: would have joined the lane with no manifest assertion at all and nothing
#: would have said so. ``test_serve_rpc_chat_turn`` now enumerates FROM this
#: tuple, against a live ``serve_rpc.manifest()``, so the day a verb is added
#: here it is advertised and tiered or the suite reds.
#:
#: Add a verb HERE when you add its ``@method`` registration, not after.
CHAT_TURN_METHODS: tuple[str, ...] = (
    CHAT_MESSAGE_METHOD,
    CHAT_STEER_METHOD,
    PEER_CHAT_EXECUTE_METHOD,
)

#: Mirrors the ``client_message_id`` normaliser's cap in the chat handler.
MAX_TURN_REQUEST_ID_LENGTH = 200

#: Cap on ``clarify_token``, matching the handler's own
#: ``safe_assignment_text(..., limit=240)``.
MAX_CLARIFY_TOKEN_LENGTH = 240
#: Cap on ``surface_prompt``, matching ``safe_assignment_text(..., limit=4000)``.
MAX_SURFACE_PROMPT_LENGTH = 4000
#: Cap on ``intent_hint``: the handler reads it through ``safe_assignment_token``,
#: which truncates at 120.
MAX_INTENT_HINT_LENGTH = 120
#: Cap on ``provider`` / ``model``, matching ``_CHAT_PROVIDER_MODEL_RE``'s own
#: ``{1,200}`` in ``persona_commands``. The CHARSET stays the handler's to
#: enforce — it refuses out loud with a sentence naming the allowed characters,
#: and duplicating the regex here would be a second place to keep correct.
MAX_MODEL_OVERRIDE_LENGTH = 200

#: The parser defaults for the two keys that are only lowered when the operator
#: moved them off the default. ``harness mission-chat message`` declares
#: ``--surface-prompt`` default ``""`` and ``--intent-hint`` default ``"chat"``,
#: and the launcher's console decorator puts the default word on EVERY ordinary
#: send — so lowering them unconditionally would put two flags on every remote
#: turn that a local turn does not carry, which is the divergence this whole
#: lane exists to prevent.
SURFACE_PROMPT_DEFAULT = ""
INTENT_HINT_DEFAULT = "chat"

#: ``--requested-by`` of the operator's own send through :func:`lower_chat_message` — and of a too-late
#: steer's own turn at a one-shot Work run, which is that send (``chat_turn_commit/leftover_steer.py``).
OPERATOR_REQUESTED_BY = "gateway_device"

class ChatTurnInvalid(Exception):
    """A refusable request. ``reason`` is what the client branches on."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


class ChatTurnSpawnRefused(Exception):
    """The transport will not start a turn right now. Raised BY the seam.

    The drain is the case that forced this to exist. ``serve.py`` deliberately
    keeps answering the method lane while draining, on the argued grounds that
    an inline handler "cannot be cut off half-done" — the office writes land
    atomically and the replacement runtime reads the same file. A chat turn is
    the counter-example that argument itself names: it is precisely the work the
    drain exists to protect, and accepting one onto a pool that is being joined
    would be the recycle-mid-turn defect with an ack on it. So the seam refuses,
    and it refuses HERE rather than by returning ``None`` for its whole self,
    because "this transport has no worker lane" and "this transport is shutting
    down" are different facts and a client retries only one of them.
    """

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


#: What kind of refusal a chat turn answered with. The transport turns the kind into its own
#: error code (``serve_rpc`` maps it at its methods), so the turn never imports the dispatcher.
REFUSED_INVALID = "invalid"
REFUSED_CONFLICT = "conflict"
REFUSED_UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ChatTurnRefusal:
    """An acceptance refusal; its ``data`` always carries the retry answer for its ``reason``."""

    kind: str
    message: str
    data: dict[str, Any]

    def __post_init__(self) -> None:
        # MUTATION: drop this stamp and test_turn_retry's acceptance refusal reads no retry answer.
        object.__setattr__(self, "data", {**self.data, **retry_fields(self.data.get("reason"))})


@dataclass(frozen=True)
class ChatTurnOutcome:
    result: dict[str, Any] | None = None
    refusal: ChatTurnRefusal | None = None


@dataclass(frozen=True)
class ChatTurnRequest:
    """One validated remote chat turn, ready to be lowered to argv."""

    verb: str
    turn_request_id: str
    #: The scope a replayed ``turn_request_id`` is checked against. The chat
    #: root when the client named one, otherwise the persona reference the send
    #: is aimed at — because a send that mints its own thread has no root yet
    #: and "no scope" would let one key answer for two different targets.
    session_scope: str
    #: The MESSAGE: every token that says what this turn is. It is what the
    #: accept receipt fingerprints, so a re-send that changes any of it is
    #: refused ``turn_payload_conflict``.
    argv: list[str]
    correlation_id: str | None = None
    peer_root: str | None = None
    client_scope: str | None = None
    #: How the reply comes BACK (``--stream``), never what was sent. Kept out of
    #: :attr:`argv` so it is out of the fingerprint: a client that re-sends the
    #: same ``turn_request_id`` buffered after a streamed first send (a
    #: restarted launcher) is presenting the same message, and is answered as a
    #: replay rather than refused.
    delivery_flags: tuple[str, ...] = ()
    #: Turn-scoped secrets (RT-COURSE-TURN-SECRETS): held in the serve process for the
    #: turn's duration (``agent_runtime.chat_turn.engine.turn_secrets``), never in :attr:`argv` — so never
    #: in the fingerprint, the accept receipt or a replay ack. ``course_credential`` is
    #: the parsed ``RealmSyncCredential`` the Launcher brokered.
    secrets: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)
    #: A first send's ``start`` (``first_send_start.StartRequest``): the accept picks its instance and chat.
    start: Any = None

    @property
    def spawn_argv(self) -> list[str]:
        """The argv the worker runs: the message plus its delivery flags."""

        return [*self.argv, *self.delivery_flags]


# ── a send lowered to argv ───────────────────────────────────────────────────


def chat_send_refusal(exc: Exception) -> ChatTurnOutcome:
    """The typed refusal of a send its reader or the turn refused: ``ChatTurnInvalid`` is invalid params, a
    ``ConversationOwnerError`` a chat this account may not use."""

    if isinstance(exc, ChatTurnInvalid):
        return ChatTurnOutcome(refusal=ChatTurnRefusal(kind=REFUSED_INVALID, message=exc.message,
                                                       data={"reason": exc.reason}))
    return ChatTurnOutcome(refusal=ChatTurnRefusal(
        kind=REFUSED_CONFLICT, message="This conversation is unavailable for this account.",
        data={"reason": getattr(exc, "reason", "")}))


def _stored_parts(store: Callable[[Any], list[str]], parts: tuple[Any, ...], invalid: type[Exception]) -> list[str]:
    try:
        return store(parts) if parts else []
    except invalid as exc:
        raise ChatTurnInvalid(exc.reason, exc.message) from exc


def lower_chat_message(send: ChatMessageSend) -> ChatTurnRequest:
    """A checked operator message -> the argv a local send would have used."""

    argv: list[str] = [
        "harness",
        "mission-chat",
        "message",
        "--persona",
        send.persona_id,
        "--message",
        send.message,
        # THE key: mission chat calls ``turn_request_id`` ``client_message_id``, and the turn journal keyed on it
        # is what makes a repeated send an ``idempotent_replay``. The bytes pass through unchanged.
        "--client-message-id",
        send.turn_request_id,
        # The one field of the send the SERVER decides: a client that could type it would name its own provenance.
        "--requested-by",
        OPERATOR_REQUESTED_BY,
        "--json",
    ]
    if send.session_id:
        argv += ["--session-id", send.session_id]
    if send.client_scope:
        argv += ["--client-scope", send.client_scope]
    argv += [arg for name in send.skills for arg in ("--skill", name)]
    if send.persona_instance_id:
        argv += ["--persona-instance-id", send.persona_instance_id]
    if send.title:
        argv += ["--title", send.title]
    if send.new_session:
        argv.append("--new-session")
    if send.max_seconds is not None:
        argv += ["--max-seconds", repr(send.max_seconds)]
    # R-C8's seven, each lowered only when the operator expressed it: an absent optional is the absence of a flag,
    # because the CLI tells "not given" from "given as the default" and a remote turn is the same execution.
    if send.provider:
        argv += ["--provider", send.provider]
    if send.model:
        argv += ["--model", send.model]
    if send.use_agent_default:
        argv.append("--use-agent-default")
    if send.clarify_token:
        argv += ["--clarify-token", send.clarify_token]
    if send.surface_prompt and send.surface_prompt != SURFACE_PROMPT_DEFAULT:
        argv += ["--surface-prompt", send.surface_prompt]
    if send.intent_hint and send.intent_hint != INTENT_HINT_DEFAULT:
        argv += ["--intent-hint", send.intent_hint]
    if send.retry_of:
        argv += ["--retry-of", send.retry_of]
    if send.turn_provider:
        argv += ["--turn-provider", send.turn_provider]
    if send.turn_model:
        argv += ["--turn-model", send.turn_model]
    if send.input_mode:
        argv += ["--input-mode", send.input_mode]
    if send.interrupted:
        argv.append("--interrupted")
    # RT-OPERATOR-CHAT-SEND-PERSONA: pasted images ride as stored references, never bytes or paths.
    for ref in _stored_parts(store_images, send.images, OperatorImagesInvalid):
        argv += [IMAGE_FLAG, ref]
    # RT-MISSION-CHAT-MESSAGE-TAKES: reviewed files ride the same way (``operator_files``).
    for ref in _stored_parts(store_files, send.files, OperatorFilesInvalid):
        argv += [FILE_FLAG, ref]

    delivery = ("--stream",) if send.stream else ()
    if send.prepare_spoken_reply:
        delivery += ("--prepare-spoken-reply",)
    return ChatTurnRequest(
        verb=CHAT_MESSAGE_METHOD,
        turn_request_id=send.turn_request_id,
        session_scope=send.session_id or send.persona_instance_id or f"persona:{send.persona_id}",
        argv=argv,
        correlation_id=send.correlation_id,
        delivery_flags=delivery,
        client_scope=send.client_scope,
        secrets={"course_credential": send.course_credential} if send.course_credential is not None else {},
        start=send.start,
    )


#: The one refusal for a peer's ``clarify_token`` this install will not take: unknown, or not that
#: peer's. One kind for both, so a peer cannot tell whether a ticket exists (review w1127m.47).
CLARIFY_TOKEN_FOREIGN = "clarify_token_foreign"


def peer_clarify_token(token: str, *, peer_install_id: str) -> tuple[str, str]:
    """``(token, the thread its question was asked in)`` for a peer's ``clarify_token``, else ``("", "")``.

    Plan ``agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` D6. The token is a 48-bit LOOKUP key, not a
    secret, so the right to answer is the BINDING: the ticket must record that its question was asked in a turn this
    same peer sent (``requested_by`` ``peer:<install id>``), and ``peer_install_id`` comes off the authenticated edge.
    An unknown token and another peer's both refuse :data:`CLARIFY_TOKEN_FOREIGN` with one message.
    """

    if not token:
        return "", ""
    from agent_runtime.chats import PersonaChatClarifyTicketStore
    from agent_runtime.vocabulary import PEER_REQUESTED_BY_PREFIX

    ticket = PersonaChatClarifyTicketStore().resolve(token) or {}
    session = str(ticket.get("chat_session_id") or "")
    # MUTATION: accept any resolvable ticket here and test_a_peer_answers_only_a_question_its_own_turn_asked reddens.
    if not session or ticket.get("requested_by") != f"{PEER_REQUESTED_BY_PREFIX}{peer_install_id}":
        raise ChatTurnInvalid(
            CLARIFY_TOKEN_FOREIGN,
            "invalid params: clarify_token names no question an agent of this install asked you; "
            "answer in their thread with session_id instead",
        )
    return token, session


def lower_peer_chat(send: PeerChatSend) -> ChatTurnRequest:
    """A paired install's checked send -> the argv a local send would use.

    **One ``target``, split here:** a ``personainst_*`` handle names the instance, by this install's own rule, so
    the asking install never has to know it. **No sender field:** this install cannot verify which agent on the
    other machine asked, so who asked belongs in the message body, where it reads as what the sender wrote.
    """

    from agent_runtime.vocabulary import safe_assignment_token
    from agent_runtime.vocabulary import PEER_REQUESTED_BY_PREFIX

    clarify_token, clarify_session = peer_clarify_token(send.clarify_token, peer_install_id=send.peer_install_id)
    target = send.target
    instance_id = target if safe_assignment_token(target).startswith("personainst_") else ""
    argv: list[str] = [
        "harness",
        "mission-chat",
        "message",
        "--persona",
        target,
        "--message",
        send.message,
        "--client-message-id",
        send.turn_request_id,
        # The one field of the send this server decides.
        "--requested-by",
        f"{PEER_REQUESTED_BY_PREFIX}{send.peer_install_id}",
        "--json",
    ]
    if send.session_id:
        argv += ["--session-id", send.session_id]
    if instance_id:
        argv += ["--persona-instance-id", instance_id]
    if send.title:
        argv += ["--title", send.title]
    if send.new_session:
        argv.append("--new-session")
    if send.max_seconds is not None:
        argv += ["--max-seconds", repr(send.max_seconds)]
    if clarify_token:
        argv += ["--clarify-token", clarify_token]

    return ChatTurnRequest(
        verb=PEER_CHAT_EXECUTE_METHOD,
        peer_root=clarify_session or send.session_id or None,
        turn_request_id=send.turn_request_id,
        # The proven peer install rides the replay SCOPE: ``turn_request_id`` is minted on the OTHER install, so
        # two paired installs could present the same one; scoping by the proven id makes a cross-install replay
        # unrepresentable.
        session_scope=f"{PEER_REQUESTED_BY_PREFIX}{send.peer_install_id}/"
        + (clarify_session or send.session_id or instance_id or f"persona:{target}"),
        argv=argv,
        correlation_id=send.correlation_id,
    )


def lower_chat_steer(send: ChatSteerSend) -> ChatTurnRequest:
    """A checked steer -> ``harness mission-chat steer`` argv."""

    argv: list[str] = [
        "harness",
        "mission-chat",
        "steer",
        "--session-id",
        send.session_id,
        "--message",
        send.message,
        "--client-message-id",
        send.turn_request_id,
        "--json",
    ]
    if send.persona_id:
        argv += ["--persona", send.persona_id]
    if send.persona_instance_id:
        argv += ["--persona-instance-id", send.persona_instance_id]

    return ChatTurnRequest(
        verb=CHAT_STEER_METHOD,
        turn_request_id=send.turn_request_id,
        session_scope=send.session_id,
        argv=argv,
        correlation_id=send.correlation_id,
        client_scope=send.client_scope,
    )


# ── the accept ───────────────────────────────────────────────────────────────

#: Refusal reasons, spelled where both the service and its tests can name them. The error
#: numbers are ``serve_rpc``'s: a refusal carries its kind (``REFUSED_*``) and the method maps it.
REASON_LANE_UNAVAILABLE = "chat_turn_lane_unavailable"

#: Prefix on every server-minted chat-turn request id. Serve request ids are
#: normally CLIENT-chosen, and the inflight table is keyed per owner precisely
#: because two connections may legitimately pick the same one. A server-minted
#: id shares that namespace, so it is prefixed AND random: the prefix makes it
#: greppable in a frame log as "the runtime chose this", and the uuid makes a
#: collision with a client's own id a non-question.
CHAT_TURN_REQUEST_ID_PREFIX = "chat-"


def mint_chat_turn_request_id() -> str:
    import uuid

    return f"{CHAT_TURN_REQUEST_ID_PREFIX}{uuid.uuid4().hex[:16]}"


@dataclass(frozen=True)
class _ChatVerb:
    """One chat verb's row: how its send becomes a request, and which scope admits it."""

    lower: Callable[[Any], ChatTurnRequest]
    admission_scope: Callable[[str], str]
    on_accepted: Callable[[Any], None] | None = None


def _own_scope(session_scope: str) -> str:
    return session_scope


def _ready_on_first_message(send: ChatMessageSend) -> None:
    """An agent's first accepted message readies it (owner 2026-11-22).

    The same demand as a selection's prewarm, queued behind the turn (the warm
    waits out a live turn), so the send pays nothing. A refusal (an id that
    names no roster persona) leaves the readiness where it was.
    MUTATION: drop the call and test_readiness_demand's "an agent's first
    message readies it" reddens.

    A send into Home's ready chat takes it off Home here, before the ack, so the
    next ``runtime.home.next_chat.ensure`` mints a fresh chat and the sent chat is
    already listed (RT-PKG-HANDING-OUT-HOMES-READY-CHAT-RESERVES-IT). MUTATION:
    drop ``promote_on_send`` and test_home_ready_chat_taken_at_accept reddens.
    """

    from agent_runtime.chat_turn.warmup.persona_prewarm import request_persona_prewarm
    from agent_runtime.chats import promote_on_send

    promote_on_send(send.session_id or None)
    try:
        request_persona_prewarm({"persona_id": send.persona_id})
    except Exception:
        logger.debug("ready-on-first-message skipped", exc_info=True)


def _peer_target_scope(session_scope: str) -> str:
    """A peer turn's session scope is ``<peer>/<target>``; it is admitted on the target."""

    return session_scope.partition('/')[2]


#: The chat verbs ``perform_chat_turn`` serves, keyed by each send's ``verb``.
_CHAT_VERBS: Mapping[str, _ChatVerb] = {
    CHAT_MESSAGE_METHOD: _ChatVerb(lower_chat_message, _own_scope, _ready_on_first_message),
    CHAT_STEER_METHOD: _ChatVerb(lower_chat_steer, _own_scope),
    PEER_CHAT_EXECUTE_METHOD: _ChatVerb(lower_peer_chat, _peer_target_scope),
}


def perform_chat_turn(
    send: ChatSend,
    *,
    spawn: Callable[[str, list[str], str], None] | None,
) -> ChatTurnOutcome:
    """Dedupe and hand ONE checked chat send to a worker; then run the verb's accept step (a message readies its
    agent) when the turn was not refused. The send's params were read by the transport (``chat_send_params``)."""

    outcome = _perform_chat_turn(send, spawn=spawn)
    chat_verb = _CHAT_VERBS.get(send.verb)
    if outcome.refusal is None and chat_verb is not None and chat_verb.on_accepted is not None:
        chat_verb.on_accepted(send)
    return outcome


def _admitted_principal(send: ChatSend, request: ChatTurnRequest, *, session_id: str | None, new_session: bool) -> Any:
    """Who this send acts as, checked before any receipt: the live principal; for a peer's send, that peer bound to
    the one chat it may use (refused ``foreign_session`` otherwise); and an account-scoped send's chat access."""

    from agent_runtime.chats import (
        ChatPrincipal, ConversationOwnerError, current_chat_principal, peer_chat_selection, require_peer_chat,
        validate_conversation_access,
    )

    principal = current_chat_principal()
    if principal is not None:
        principal.require_live()
    if send.verb == PEER_CHAT_EXECUTE_METHOD:
        peer = send.peer_install_id
        if principal is None:
            principal = ChatPrincipal(peer_install_id=peer)
        if principal.peer_install_id != peer:
            raise ConversationOwnerError("foreign_session")
        if request.peer_root and session_id and request.peer_root != session_id:
            raise ConversationOwnerError("foreign_session")
        root = request.peer_root
        if not root and not new_session:
            root = peer_chat_selection(send.target, peer)
        if root:
            require_peer_chat(root, peer)
        principal = replace(principal, peer_session_id=root)
    if request.client_scope is not None:
        validate_conversation_access({"client_scope": request.client_scope,
                                     "session_id": session_id,
                                     # A start picks (or makes) a chat this account owns, like a mint.
                                     "new_session": new_session or request.start is not None})
    return principal


def _require_peer_replay(record: Any, request: ChatTurnRequest, peer: str) -> None:
    """A peer replays only its own receipt: the chat it was bound to, or, for a first send that failed before it had
    a chat (an unknown teammate), only its own peer-scoped failure receipt. Else ``foreign_session``."""

    from agent_runtime.chats import ConversationOwnerError, require_peer_chat

    if record.peer_root:
        require_peer_chat(record.peer_root, peer)
    elif request.peer_root or (record.state != STATE_ACCEPTED and not record.exit_code):
        raise ConversationOwnerError("foreign_session")


def _perform_chat_turn(
    send: ChatSend,
    *,
    spawn: Callable[[str, list[str], str], None] | None,
) -> ChatTurnOutcome:
    """Validate, dedupe, and hand ONE chat turn to a worker.

    ``spawn`` takes the minted request id, the argv, and the ``turn_request_id``
    the receipt is keyed on, and starts the turn on a worker. It may raise
    :class:`ChatTurnSpawnRefused` to decline (a drain). It is the transport's, injected rather than imported, for the reason
    every seam in this lane is injected: a service that reached into
    ``serve.py`` for a thread pool could not be tested without one, and a
    context built by a test or by a future non-duplex transport must be able to
    say honestly that it has no worker lane.

    The ORDER is reserve → record → spawn, and never reserve → spawn → record.
    See ``ChatTurnReservation.mark_accepted`` for which way this lane chooses to
    lose.
    """

    from agent_runtime.chat_turn.engine.message_admission import require_new_message
    from agent_runtime.chats import ConversationOwnerError, chat_principal_scope

    verb = send.verb
    peer = getattr(send, "peer_install_id", "")
    session_id = getattr(send, "session_id", "") or None
    new_session = bool(getattr(send, "new_session", False))
    try:
        chat_verb = _CHAT_VERBS.get(verb)
        if chat_verb is None:  # pragma: no cover - the registry is the only caller
            raise ChatTurnInvalid("unknown_chat_verb", f"unknown chat verb: {verb}")
        request = chat_verb.lower(send)
        principal = _admitted_principal(send, request, session_id=session_id, new_session=new_session)
    except (ConversationOwnerError, ChatTurnInvalid) as exc:
        return chat_send_refusal(exc)

    if spawn is None:
        # Not an error and not a fallback: a transport with no worker lane
        # cannot run a chat turn, and pretending otherwise would mean running it
        # inline on whatever loop asked. Refused with its own reason so a client
        # can tell "this runtime will not" from "this runtime cannot here".
        return ChatTurnOutcome(
            refusal=ChatTurnRefusal(
                kind=REFUSED_UNAVAILABLE,
                message=(
                    "this transport has no chat-turn worker lane; chat turns are "
                    "accepted on a serve loop"
                ),
                data={"reason": REASON_LANE_UNAVAILABLE},
            )
        )

    try:
        with reserve_chat_turn(
            turn_request_id=request.turn_request_id,
            verb=request.verb,
            session_scope=request.session_scope,
            admission_scope=(principal.peer_session_id if principal else None)
            or getattr(request.start, "admission_scope", None) or chat_verb.admission_scope(request.session_scope),
        ) as reservation:
            reservation.verify_payload([*request.argv, *getattr(request.start, "tokens", ())])
            # An ``allocating`` receipt is a first send's frozen choice: it resumes, never replays.
            if reservation.replayed and reservation.state not in (None, STATE_ALLOCATING):
                if verb == PEER_CHAT_EXECUTE_METHOD:
                    _require_peer_replay(reservation.record, request, peer)
                return ChatTurnOutcome(result=reservation.replay_ack())
            if verb == CHAT_MESSAGE_METHOD and session_id:
                require_new_message(request.session_scope, request.turn_request_id, request.client_scope)
            ack: dict[str, Any] = {
                "turn_request_id": request.turn_request_id,
                "accepted": True,
                **chat_observation_guidance(),
                "state": STATE_ACCEPTED,
                "verb": request.verb,
            }
            if request.correlation_id is not None:
                ack["correlation_id"] = request.correlation_id
            spawn_argv = request.spawn_argv
            if request.start is not None:
                from agent_runtime.chat_turn.engine.first_send_start import admit_start

                start_ack, spawn_argv = admit_start(reservation, request)
                ack.update(start_ack)
            # The request id is minted HERE, before the durable write, which is
            # what lets the receipt record the very stream a reconnecting client
            # must re-attach to. A seam that minted it inside the submit and
            # returned it afterwards would force record-after-spawn, i.e. the
            # ordering ``mark_accepted`` exists to refuse.
            request_id = mint_chat_turn_request_id()
            ack["request_id"] = request_id
            if principal is not None:
                principal.require_live()
            reservation.mark_accepted(ack, request_id=request_id,
                                      peer_root=principal.peer_session_id if principal else None)
            # RT-COURSE-TURN-SECRETS: held for the turn; the serve's turn wrapper binds and
            # drops them (``_spawn_chat_turn``). A refused or failed spawn drops them here.
            turn_secrets.put(request.turn_request_id, request.secrets)
            try:
                with chat_principal_scope(principal):
                    spawn(request_id, spawn_argv, request.turn_request_id)
            except BaseException as exc:
                turn_secrets.drop(request.turn_request_id)
                if not isinstance(exc, ChatTurnSpawnRefused):
                    raise
                # The receipt is REMOVED, not left behind. A refusal is not an
                # accept, and a receipt that outlived one would answer the
                # client's honest retry with ``idempotent_replay`` for a turn
                # that never ran — the over-claim ``mark_accepted`` accepts for
                # a CRASH is not one to keep for a decision this process made
                # deliberately and can still undo.
                # A start's effects already stand: its receipt goes back to its frozen choice instead.
                _forget(request.turn_request_id) if request.start is None else reservation.mark_allocating(reservation.record.start)
                return ChatTurnOutcome(
                    refusal=ChatTurnRefusal(
                        kind=REFUSED_CONFLICT,
                        message=exc.message,
                        data={"reason": exc.reason},
                    )
                )
            ack["idempotent_replay"] = False
            ack["settled"] = False
            return ChatTurnOutcome(result=ack)
    except ConversationOwnerError as exc:
        return ChatTurnOutcome(refusal=ChatTurnRefusal(
            kind=REFUSED_CONFLICT, message="Conversation unavailable.", data={"reason": exc.reason}))
    except ChatTurnReservationError as exc:
        return ChatTurnOutcome(
            refusal=ChatTurnRefusal(
                kind=REFUSED_CONFLICT,
                message=str(exc),
                data={**exc.data, "reason": exc.code},
            )
        )
