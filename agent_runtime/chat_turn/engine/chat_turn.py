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
from functools import partial

from agent_runtime.chat_turn.engine.operator_files import FILE_FLAG, OperatorFilesInvalid, normalize_files, store_files
from agent_runtime.chat_turn.engine.operator_images import IMAGE_FLAG, OperatorImagesInvalid, normalize_images, store_images
from typing import Any, Callable, Mapping

import agent_runtime.chat_turn.engine.turn_secrets as turn_secrets

from agent_runtime.chat_turn.engine.mission_chat_outcome import retry_fields
from agent_runtime.chat_turn.engine.chat_turn_reservations import STATE_ACCEPTED, STATE_ALLOCATING, ChatTurnReservationError, forget_chat_turn as _forget, reserve_chat_turn

from agent_runtime.chat_turn.engine.chat_observation_policy import chat_observation_guidance
from agent_runtime.vocabulary import read_flag, read_text
from agent_runtime.chat_turn.engine.operator_message import MAX_MESSAGE_LENGTH
from agent_runtime.chat_turn.engine.operator_message import OperatorMessageInvalid, normalize_operator_message

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: The two method names, spelled once so the manifest test, the serve wiring and
#: the handlers cannot drift.
CHAT_MESSAGE_METHOD = "runtime.chat.message"
CHAT_STEER_METHOD = "runtime.chat.steer"
#: Gateway Stage 7. The THIRD chat verb, and the only one whose provenance the
#: server derives from the connection rather than reading off params — see
#: :func:`normalize_peer_chat_execute`.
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

#: ``--requested-by`` of the operator's own send through :func:`normalize_chat_message` — and of a too-late
#: steer's own turn at a one-shot Work run, which is that send (``chat_turn_commit/leftover_steer.py``).
OPERATOR_REQUESTED_BY = "gateway_device"

#: R-C8. Every param key :func:`normalize_chat_message` reads, sorted, spelled
#: ONCE — this tuple is what :func:`agent_runtime.serve.rpc.serve_rpc.manifest` advertises
#: under ``params``, so the advertisement cannot drift from the code that
#: honours it. A test drives the normaliser through a recording mapping and
#: asserts the two are the same set, which is the only way to keep them in step
#: without a second hand-maintained list.
#:
#: The block exists because of what the C5 field run measured on 2026-09-06:
#: the launcher's lowering could see WHICH methods a runtime has and not WHAT
#: any of them carries, so a console send decorated with ``workspace_name`` fell
#: to the argv arm — and argv to a remote install is a designed wall, not a
#: fallback. Unknown params are still ignored rather than refused (a client
#: cannot be refused for a key this runtime has never heard of), and this list
#: is what lets a client tell "ignored" from "honoured" BEFORE it sends.
CHAT_MESSAGE_PARAMS: tuple[str, ...] = (
    "clarify_token",
    "client_scope",
    "correlation_id",
    "course_credential",
    "files",
    "images",
    "input_mode",
    "intent_hint",
    "interrupted",
    "max_seconds",
    "message",
    "model",
    "new_session",
    "persona_id",
    "persona_instance_id",
    "prepare_spoken_reply",
    "provider",
    "retry_of",
    "session_id",
    "skills",
    "start",
    "stream",
    "surface_prompt",
    "title",
    "turn_model",
    "turn_provider",
    "turn_request_id",
    "use_agent_default",
)

#: The same, for :func:`normalize_chat_steer` — which R-C8 found already whole,
#: so this tuple advertises a surface rather than growing one. ``title`` is
#: absent on purpose: the steer verb has no such flag and both lanes drop a
#: defaulted one.
CHAT_STEER_PARAMS: tuple[str, ...] = (
    "client_scope",
    "correlation_id",
    "message",
    "persona_id",
    "persona_instance_id",
    "session_id",
    "turn_request_id",
)

#: The manifest's ``params`` block, before it is turned into JSON lists.
#: ``peer.agent_chat.execute`` is deliberately absent: a device reads the
#: greeting, a peer is admitted by the pairing ceremony, and the two surfaces
#: are declared in different places on purpose.
CHAT_TURN_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    CHAT_MESSAGE_METHOD: CHAT_MESSAGE_PARAMS,
    CHAT_STEER_METHOD: CHAT_STEER_PARAMS,
}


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


# ── param normalisation ──────────────────────────────────────────────────────


def _invalid(key: str, sentence: str) -> ChatTurnInvalid:
    return ChatTurnInvalid(f"{key}_invalid", f"invalid params: {sentence}")


def _text(params: dict, key: str, *, limit: int) -> str:
    return read_text(params, key, refuse=_invalid, limit=limit) or ""


def _required_text(params: dict, key: str, *, limit: int) -> str:
    value = _text(params, key, limit=limit)
    if not value:
        raise ChatTurnInvalid(
            f"{key}_required", f"invalid params: {key} must be a non-empty string"
        )
    return value


def _operator_message(params: dict) -> str:
    try:
        return normalize_operator_message(params.get("message"))
    except OperatorMessageInvalid as exc:
        raise ChatTurnInvalid(exc.reason, exc.message) from exc


_flag = partial(read_flag, refuse=_invalid)


def _correlation_id(params: dict) -> str | None:
    """Validated at the boundary, echoed on the ack, and — today — carried no
    further.

    ``harness mission-chat message`` has no ``--correlation-id`` flag, so unlike
    the six office/agent write verbs there is nowhere for the token to ride onto
    the turn's events. The honest options were to drop it silently, to refuse it,
    or to accept-and-echo. Dropping is the shape ``_correlation_id_param``'s own
    docstring already argues against (a client would diagnose with an id the
    server discarded); refusing would make the launcher's correlation discipline
    unusable on the one lane the gateway is built for. So it is accepted, fenced
    by the SAME charset/cap normaliser every other verb uses — a token that fails
    it is refused out loud, never repaired — and echoed so a client can join its
    own send to its own ack.

    What it does NOT yet do is join the turn's events, which is a named gap owned
    by ``planned/correlation-id-coverage.md`` and not by this stage: closing it
    means an argv flag on the chat verb, i.e. a change to the local lane, and
    this stage's contract is that the local lane does not move.
    """

    from agent_runtime.store import CORRELATION_ID_MAX_LEN, normalize_correlation_id

    raw = params.get("correlation_id")
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ChatTurnInvalid(
            "correlation_id_invalid",
            "invalid params: correlation_id must be a string or omitted",
        )
    token = normalize_correlation_id(raw)
    if token is None:
        raise ChatTurnInvalid(
            "correlation_id_invalid",
            "invalid params: correlation_id must be a generated token of at most "
            f"{CORRELATION_ID_MAX_LEN} characters from [A-Za-z0-9_.:-]",
        )
    return token


def _message_skill_argv(params: dict) -> list[str]:
    from agent_runtime.chats import turn_skill_names

    try:
        names = turn_skill_names(params.get("skills"))
    except ValueError as error:
        raise ChatTurnInvalid("skills_invalid", str(error)) from error
    return [arg for name in names for arg in ("--skill", name)]


def _refuse_door_conflicts(
    *,
    session_id: str | None,
    retry_of: str | None,
    provider: str | None,
    model: str | None,
    use_agent_default: bool,
    turn_provider: str | None,
    turn_model: str | None,
) -> None:
    """``normalize_chat_message``'s refusals of a send whose params contradict each other, in
    the order the door has always checked them."""

    if retry_of and not session_id:
        raise ChatTurnInvalid(
            "retry_of_requires_session",
            "invalid params: retry_of names a turn of an existing chat and requires session_id",
        )

    if use_agent_default and (provider or model):
        # The argv handler's own rule (``agent_runtime.chats.requested_chat_model_override``
        # raises ``ValueError`` for it), moved to the door. Over argv that ValueError
        # surfaces inside the turn, which on this lane would mean an ACCEPTED
        # turn that dies as a handler failure — a client that already holds an
        # ack, a receipt keyed on its ``turn_request_id``, and no answer. The
        # boundary is where a request that cannot be honoured should be refused,
        # and an invalid-params refusal with a reason is what the client branches
        # on.
        raise ChatTurnInvalid(
            "model_override_conflict",
            "invalid params: use_agent_default cannot be combined with provider "
            "or model",
        )
    if (turn_provider or turn_model) and (provider or model or use_agent_default):
        # A one-turn model beside a chat-model change would leave the chat on a model the
        # operator did not pick for it (plan REGENERATE_WITH_ANOTHER_MODEL decision 3).
        raise ChatTurnInvalid(
            "model_override_conflict",
            "invalid params: turn_provider/turn_model cannot be combined with provider, "
            "model or use_agent_default",
        )


def _max_seconds(params: dict) -> float | None:
    """``max_seconds`` when sent: a number greater than zero, else refused at the door."""

    max_seconds_raw = params.get("max_seconds")
    max_seconds: float | None = None
    if max_seconds_raw is not None:
        if isinstance(max_seconds_raw, bool) or not isinstance(
            max_seconds_raw, (int, float)
        ):
            raise ChatTurnInvalid(
                "max_seconds_invalid",
                "invalid params: max_seconds must be a number when sent",
            )
        max_seconds = float(max_seconds_raw)
        if not (max_seconds > 0):
            raise ChatTurnInvalid(
                "max_seconds_invalid",
                "invalid params: max_seconds must be greater than zero",
            )
    return max_seconds


def normalize_chat_message(params: dict) -> ChatTurnRequest:
    """``runtime.chat.message`` params → the argv a local send would have used."""

    from agent_runtime.chats import request_client_scope

    turn_request_id = _required_text(
        params, "turn_request_id", limit=MAX_TURN_REQUEST_ID_LENGTH
    )
    if (turn_request_id != params.get("turn_request_id") or "\0" in turn_request_id
            or " ".join(turn_request_id.split()) != turn_request_id):
        raise _invalid("turn_request_id", "turn_request_id must survive journal encoding unchanged")
    persona_id = _required_text(params, "persona_id", limit=200)
    from agent_runtime.chat_turn.engine.first_send_start import parse_start

    start = parse_start(params, turn_request_id, persona_id)
    message = _operator_message(params)
    session_id = _text(params, "session_id", limit=200)
    persona_instance_id = _text(params, "persona_instance_id", limit=200)
    title = _text(params, "title", limit=200)
    # R-C8, the rest of the operator's surface. Read here — before the conflict
    # rule and before the argv is built — so that the set of keys this function
    # ASKS FOR is exactly ``CHAT_MESSAGE_PARAMS``, which is what the manifest
    # advertises and what the drift test walks.
    provider = _text(params, "provider", limit=MAX_MODEL_OVERRIDE_LENGTH)
    model = _text(params, "model", limit=MAX_MODEL_OVERRIDE_LENGTH)
    use_agent_default = _flag(params, "use_agent_default")
    clarify_token = _text(params, "clarify_token", limit=MAX_CLARIFY_TOKEN_LENGTH)
    surface_prompt = _text(params, "surface_prompt", limit=MAX_SURFACE_PROMPT_LENGTH)
    intent_hint = _text(params, "intent_hint", limit=MAX_INTENT_HINT_LENGTH)
    skill_argv = _message_skill_argv(params)
    new_session = _flag(params, "new_session")
    stream = _flag(params, "stream")
    spoken_reply = _flag(params, "prepare_spoken_reply")
    if spoken_reply and not stream:
        raise _invalid("prepare_spoken_reply", "prepare_spoken_reply requires stream")
    correlation_id = _correlation_id(params)
    # D2.04: the interrupted turn this send re-runs (its client_message_id). A
    # retry always lives in an existing root, so it is refused without one;
    # WHICH turns it may name is the turn's own admission rule.
    retry_of = _text(params, "retry_of", limit=MAX_TURN_REQUEST_ID_LENGTH)
    # RT-CHAT-TURN-MODEL-AND-REDO: the model THIS turn alone runs on (never the chat's, the agent's
    # or the profile's); with ``retry_of`` naming the chat's latest delivered turn it is a redo.
    turn_provider = _text(params, "turn_provider", limit=MAX_MODEL_OVERRIDE_LENGTH)
    turn_model = _text(params, "turn_model", limit=MAX_MODEL_OVERRIDE_LENGTH)
    input_mode = _input_mode(params)
    # RT-FU-ETERNIAS-AGENT-CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES: this message cut off the agent's
    # previous reply, so the turn tells the model so (agent_runtime.chat_turn.engine.turn_interruption_note).
    interrupted = _flag(params, "interrupted")
    _refuse_door_conflicts(
        session_id=session_id, retry_of=retry_of, provider=provider, model=model,
        use_agent_default=use_agent_default, turn_provider=turn_provider, turn_model=turn_model,
    )
    max_seconds = _max_seconds(params)

    argv: list[str] = [
        "harness",
        "mission-chat",
        "message",
        "--persona",
        persona_id,
        "--message",
        message,
        # THE key. The gateway plan calls it ``turn_request_id``; mission chat
        # has called it ``client_message_id`` since long before this stage, and
        # the turn journal keyed on that name is what already makes a repeated
        # send an ``idempotent_replay`` rather than a second turn. The bytes are
        # passed through unchanged so the two names are provably one value.
        "--client-message-id",
        turn_request_id,
        # A device is not the local CLI, and the provenance says so. This is the
        # one field of the send that the SERVER decides: it is not a param,
        # cannot be a param, and a client that could type it would be naming its
        # own provenance.
        "--requested-by",
        OPERATOR_REQUESTED_BY,
        "--json",
    ]
    if session_id:
        argv += ["--session-id", session_id]
    # The owner a root this send MINTS is stamped with (RT-CHAT-MESSAGE-MINT-UNSCOPED); validated
    # by ``request_client_scope`` before any turn is admitted.
    if owner := request_client_scope(params):
        argv += ["--client-scope", owner]
    argv += skill_argv
    if persona_instance_id:
        argv += ["--persona-instance-id", persona_instance_id]
    if title:
        argv += ["--title", title]
    if new_session:
        argv.append("--new-session")
    if max_seconds is not None:
        argv += ["--max-seconds", repr(max_seconds)]
    # R-C8's seven, appended after the original set so an existing pin on a
    # send that carries none of them still reads the same argv. Each one is
    # lowered only when the operator actually expressed it: an absent optional
    # is the absence of a flag, not a flag carrying the parser's own default,
    # because the CLI tells "not given" from "given as the default" for several
    # of these and a remote turn must be the same execution as a local one.
    if provider:
        argv += ["--provider", provider]
    if model:
        argv += ["--model", model]
    if use_agent_default:
        argv.append("--use-agent-default")
    if clarify_token:
        argv += ["--clarify-token", clarify_token]
    if surface_prompt and surface_prompt != SURFACE_PROMPT_DEFAULT:
        argv += ["--surface-prompt", surface_prompt]
    if intent_hint and intent_hint != INTENT_HINT_DEFAULT:
        argv += ["--intent-hint", intent_hint]
    if retry_of:
        argv += ["--retry-of", retry_of]
    if turn_provider:
        argv += ["--turn-provider", turn_provider]
    if turn_model:
        argv += ["--turn-model", turn_model]
    if input_mode:
        argv += ["--input-mode", input_mode]
    if interrupted:
        argv.append("--interrupted")
    # RT-OPERATOR-CHAT-SEND-PERSONA: pasted images ride as stored references, never bytes or paths.
    for ref in _image_refs(params):
        argv += [IMAGE_FLAG, ref]
    # RT-MISSION-CHAT-MESSAGE-TAKES: reviewed files ride the same way (``agent_runtime.chat_turn.engine.operator_files``).
    for ref in _file_refs(params):
        argv += [FILE_FLAG, ref]

    delivery = ("--stream",) if stream else ()
    if spoken_reply:
        delivery += ("--prepare-spoken-reply",)
    return ChatTurnRequest(
        verb=CHAT_MESSAGE_METHOD,
        turn_request_id=turn_request_id,
        session_scope=session_id or persona_instance_id or f"persona:{persona_id}",
        argv=argv,
        correlation_id=correlation_id,
        delivery_flags=delivery,
        client_scope=owner,
        secrets=_course_secrets(params),
        start=start,
    )


def _course_secrets(params: dict) -> dict[str, Any]:
    """``course_credential`` parsed at the door (an invalid or expired one refuses with
    ``course_authoring``'s own reason), held as a turn secret, never lowered to argv."""

    raw = params.get("course_credential")
    if raw is None:
        return {}
    from agent_runtime.work import CourseRefused, parse_credential

    try:
        credential = parse_credential(raw)
    except CourseRefused as exc:
        raise ChatTurnInvalid(exc.reason.value, f"invalid params: {exc}") from None
    if credential.is_expired():
        raise ChatTurnInvalid("course_credential_expired", "invalid params: course credential expired; re-broker it")
    return {"course_credential": credential}


#: ``runtime.chat.message``'s ``input_mode`` words (RT-CHAT-TURN-INPUT-MODE): how the operator made the message.
INPUT_MODES = ("typed", "voice")


def _input_mode(params: dict) -> str | None:
    """``input_mode`` when sent (``typed`` / ``voice``), else None: an absent mode is typed and adds no flag."""

    value = params.get("input_mode")
    if value is None:
        return None
    if value not in INPUT_MODES:
        raise ChatTurnInvalid("input_mode_invalid", "invalid params: input_mode is typed or voice")
    return value


def _image_refs(params: dict) -> list[str]:
    """Validate and store the send's ``images`` (``agent_runtime.chat_turn.engine.operator_images``); their references."""

    try:
        images = normalize_images(params.get("images"))
        return store_images(images) if images else []
    except OperatorImagesInvalid as exc:
        raise ChatTurnInvalid(exc.reason, exc.message) from exc


def _file_refs(params: dict) -> list[str]:
    """Validate and store the send's ``files`` (``agent_runtime.chat_turn.engine.operator_files``); their references."""

    try:
        files = normalize_files(params.get("files"))
        return store_files(files) if files else []
    except OperatorFilesInvalid as exc:
        raise ChatTurnInvalid(exc.reason, exc.message) from exc


#: The one refusal for a peer's ``clarify_token`` this install will not take: unknown, or not that
#: peer's. One kind for both, so a peer cannot tell whether a ticket exists (review w1127m.47).
CLARIFY_TOKEN_FOREIGN = "clarify_token_foreign"


def peer_clarify_token(params: dict, *, peer_install_id: str) -> tuple[str, str]:
    """``(token, the thread its question was asked in)`` for a peer's ``clarify_token``, else ``("", "")``.

    Plan ``agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` D6. The token is a 48-bit LOOKUP
    key, not a secret (``persona_chat_continuity.clarify_tickets``), so it grants nothing by being known:
    the right to answer is the BINDING. The ticket must record that its question was asked in a turn
    this same peer sent (``requested_by`` ``peer:<install id>``), and ``peer_install_id`` comes off the
    authenticated edge, never a param. An unknown token and another peer's (or this install's own
    operator's) both refuse :data:`CLARIFY_TOKEN_FOREIGN` with one message. A peer reseeded since it
    asked has a new install id and is refused too: fail closed, the asker re-asks by ``session_id``.
    An accepted answer still meets the handler's own session guards and this install's approval policy.
    """

    token = _text(params, "clarify_token", limit=MAX_CLARIFY_TOKEN_LENGTH)
    if not token:
        return "", ""
    from agent_runtime.chats import PersonaChatClarifyTicketStore
    from agent_runtime.devices import PEER_REQUESTED_BY_PREFIX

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


def normalize_peer_chat_execute(
    params: dict, *, peer_install_id: str
) -> ChatTurnRequest:
    """``peer.agent_chat.execute`` params → the argv a local send would use.

    Gateway Stage 7. The sibling of :func:`normalize_chat_message` and the
    differences are all one difference: **who is asking is not in the params.**

    ``peer_install_id`` is a keyword-only ARGUMENT rather than a param key, and
    that is the whole security posture of this verb expressed as a signature.
    The caller of this function is the RPC handler, which reads the id off
    ``context.caller`` — a value ``call_authorization.caller_for_connection``
    minted from an authenticated connection whose HMAC verified against a row in
    ``gateway/peers.json``. There is no params key by which a peer can name a
    different install, because the field a peer could type does not exist. A
    ``correlation_id``, by contrast, is exactly the thing a caller MAY choose,
    and it is carried here for the reason the plan's own drift addendum names:
    *a token is correlation, NEVER identity.* The two facts arrive on this
    function by two different routes precisely so they cannot be confused.

    **One ``target``, split here rather than by the dialler.** A local send
    splits a ``personainst_*`` handle out of the persona slot before it calls
    the handler; this door does the same with the same rule, because the
    conventions for naming an instance are B's own and A must not have to know
    them. What A sends is the string its agent wrote after the ``/``.

    **No sender field, and the omission is deliberate.** The obvious courtesy is
    a ``sender_persona`` param so B's operator sees which agent on A asked. It
    is not here, because B cannot verify it: it would render, in B's chat, an
    unverified claim about an agent on another machine, styled exactly like a
    verified one. Who asked belongs in the message body, where it reads as what
    it is — something the sender wrote.
    """

    peer_install_id = str(peer_install_id or "").strip()
    if not peer_install_id:
        # Unreachable through the RPC door (its handler refuses a non-peer
        # caller before it gets here) and refused anyway, because a normaliser
        # that silently produced a turn with no provenance would be one edit
        # away from being the door.
        raise ChatTurnInvalid(
            "peer_install_unknown",
            "invalid params: a peer-executed chat turn needs an authenticated "
            "peer install, and this connection proved none",
        )

    turn_request_id = _required_text(
        params, "turn_request_id", limit=MAX_TURN_REQUEST_ID_LENGTH
    )
    target = _required_text(params, "target", limit=200)
    message = _operator_message(params)
    session_id = _text(params, "session_id", limit=200)
    title = _text(params, "title", limit=200)
    new_session = _flag(params, "new_session")
    correlation_id = _correlation_id(params)
    clarify_token, clarify_session = peer_clarify_token(params, peer_install_id=peer_install_id)

    max_seconds_raw = params.get("max_seconds")
    max_seconds: float | None = None
    if max_seconds_raw is not None:
        if isinstance(max_seconds_raw, bool) or not isinstance(
            max_seconds_raw, (int, float)
        ):
            raise ChatTurnInvalid(
                "max_seconds_invalid",
                "invalid params: max_seconds must be a number when sent",
            )
        max_seconds = float(max_seconds_raw)
        if not (max_seconds > 0):
            raise ChatTurnInvalid(
                "max_seconds_invalid",
                "invalid params: max_seconds must be greater than zero",
            )

    from agent_runtime.vocabulary import safe_assignment_token
    from agent_runtime.devices import PEER_REQUESTED_BY_PREFIX

    instance_id = target if safe_assignment_token(target).startswith("personainst_") else ""

    argv: list[str] = [
        "harness",
        "mission-chat",
        "message",
        "--persona",
        target,
        "--message",
        message,
        "--client-message-id",
        turn_request_id,
        # The one field of the send this server decides. See the docstring.
        "--requested-by",
        f"{PEER_REQUESTED_BY_PREFIX}{peer_install_id}",
        "--json",
    ]
    if session_id:
        argv += ["--session-id", session_id]
    if instance_id:
        argv += ["--persona-instance-id", instance_id]
    if title:
        argv += ["--title", title]
    if new_session:
        argv.append("--new-session")
    if max_seconds is not None:
        argv += ["--max-seconds", repr(max_seconds)]
    if clarify_token:
        argv += ["--clarify-token", clarify_token]

    return ChatTurnRequest(
        verb=PEER_CHAT_EXECUTE_METHOD,
        peer_root=clarify_session or session_id or None,
        turn_request_id=turn_request_id,
        # The peer install rides the replay SCOPE, which the two local verbs
        # have no equivalent of and this one needs: ``turn_request_id`` is
        # minted on the OTHER install, so two paired installs could legitimately
        # present the same one, and a replay answered out of the wrong install's
        # receipt would hand install C the ack for install B's turn. Scoping by
        # the proven id makes that unrepresentable rather than unlikely.
        session_scope=f"{PEER_REQUESTED_BY_PREFIX}{peer_install_id}/"
        + (clarify_session or session_id or instance_id or f"persona:{target}"),
        argv=argv,
        correlation_id=correlation_id,
    )


def normalize_chat_steer(params: dict) -> ChatTurnRequest:
    """``runtime.chat.steer`` params → ``harness mission-chat steer`` argv."""

    from agent_runtime.chats import request_client_scope

    turn_request_id = _required_text(
        params, "turn_request_id", limit=MAX_TURN_REQUEST_ID_LENGTH
    )
    session_id = _required_text(params, "session_id", limit=200)
    message = _operator_message(params)
    persona_id = _text(params, "persona_id", limit=200)
    persona_instance_id = _text(params, "persona_instance_id", limit=200)
    correlation_id = _correlation_id(params)

    argv: list[str] = [
        "harness",
        "mission-chat",
        "steer",
        "--session-id",
        session_id,
        "--message",
        message,
        "--client-message-id",
        turn_request_id,
        "--json",
    ]
    if persona_id:
        argv += ["--persona", persona_id]
    if persona_instance_id:
        argv += ["--persona-instance-id", persona_instance_id]

    return ChatTurnRequest(
        verb=CHAT_STEER_METHOD,
        turn_request_id=turn_request_id,
        session_scope=session_id,
        argv=argv,
        correlation_id=correlation_id,
        client_scope=request_client_scope(params),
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
    """One chat verb's row: how its params become a request, and which scope admits it."""

    normalize: Callable[[dict, str], ChatTurnRequest]
    admission_scope: Callable[[str], str]
    on_accepted: Callable[[dict], None] | None = None


def _own_scope(session_scope: str) -> str:
    return session_scope


def _ready_on_first_message(params: dict) -> None:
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

    promote_on_send(params.get("session_id"))
    try:
        request_persona_prewarm({"persona_id": params.get("persona_id")})
    except Exception:
        logger.debug("ready-on-first-message skipped", exc_info=True)


def _peer_target_scope(session_scope: str) -> str:
    """A peer turn's session scope is ``<peer>/<target>``; it is admitted on the target."""

    return session_scope.partition('/')[2]


#: The chat verbs ``perform_chat_turn`` serves. The peer normaliser is handed
#: ``peer_install_id or ""`` rather than guarded here: it refuses an empty one
#: with its own typed reason, so there is one place that decides what "no proven
#: peer" means. The other two ignore the peer id.
_CHAT_VERBS: Mapping[str, _ChatVerb] = {
    CHAT_MESSAGE_METHOD: _ChatVerb(
        lambda params, _peer: normalize_chat_message(params), _own_scope, _ready_on_first_message,
    ),
    CHAT_STEER_METHOD: _ChatVerb(lambda params, _peer: normalize_chat_steer(params), _own_scope),
    PEER_CHAT_EXECUTE_METHOD: _ChatVerb(
        lambda params, peer: normalize_peer_chat_execute(params, peer_install_id=peer),
        _peer_target_scope,
    ),
}


def perform_chat_turn(
    params: dict,
    *,
    verb: str,
    spawn: Callable[[str, list[str], str], None] | None,
    peer_install_id: str | None = None,
) -> ChatTurnOutcome:
    """Validate, dedupe, and hand ONE chat turn to a worker; then run the verb's
    accept step (a message readies its agent) when the turn was not refused."""

    outcome = _perform_chat_turn(params, verb=verb, spawn=spawn, peer_install_id=peer_install_id)
    chat_verb = _CHAT_VERBS.get(verb)
    if outcome.refusal is None and chat_verb is not None and chat_verb.on_accepted is not None:
        chat_verb.on_accepted(params)
    return outcome


def _perform_chat_turn(
    params: dict,
    *,
    verb: str,
    spawn: Callable[[str, list[str], str], None] | None,
    peer_install_id: str | None = None,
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
    from agent_runtime.chats import (
        ChatPrincipal, chat_principal_scope, current_chat_principal, peer_chat_selection,
        require_peer_chat, validate_conversation_access,
    )
    from agent_runtime.chats import ConversationOwnerError

    try:
        chat_verb = _CHAT_VERBS.get(verb)
        if chat_verb is None:  # pragma: no cover - the registry is the only caller
            raise ChatTurnInvalid("unknown_chat_verb", f"unknown chat verb: {verb}")
        request = chat_verb.normalize(params, peer_install_id or "")
        principal = current_chat_principal()
        if principal is not None:
            principal.require_live()
        if verb == PEER_CHAT_EXECUTE_METHOD:
            peer = peer_install_id or ""
            if principal is None:
                principal = ChatPrincipal(peer_install_id=peer)
            if principal.peer_install_id != peer:
                raise ConversationOwnerError("foreign_session")
            if request.peer_root and params.get("session_id") and request.peer_root != params["session_id"]:
                raise ConversationOwnerError("foreign_session")
            root = request.peer_root
            if not root and not params.get("new_session"):
                root = peer_chat_selection(params["target"].strip(), peer)
            if root:
                require_peer_chat(root, peer)
            principal = replace(principal, peer_session_id=root)
        if request.client_scope is not None:
            validate_conversation_access({"client_scope": request.client_scope,
                                         "session_id": params.get("session_id"),
                                         # A start picks (or makes) a chat this account owns, like a mint.
                                         "new_session": params.get("new_session") is True or request.start is not None})
    except ConversationOwnerError as exc:
        return ChatTurnOutcome(refusal=ChatTurnRefusal(
            kind=REFUSED_CONFLICT, message="This conversation is unavailable for this account.",
            data={"reason": exc.reason}))
    except ChatTurnInvalid as exc:
        return ChatTurnOutcome(
            refusal=ChatTurnRefusal(
                kind=REFUSED_INVALID,
                message=exc.message,
                data={"reason": exc.reason},
            )
        )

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
                    original = reservation.record.peer_root
                    if original:
                        require_peer_chat(original, peer)
                    # A failed first send (e.g. unknown teammate) never had a root. Only
                    # its own peer-scoped failure receipt can be replayed.
                    elif request.peer_root or (reservation.record.state != STATE_ACCEPTED
                                               and not reservation.record.exit_code):
                        raise ConversationOwnerError("foreign_session")
                return ChatTurnOutcome(result=reservation.replay_ack())
            if verb == CHAT_MESSAGE_METHOD and params.get("session_id"):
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
