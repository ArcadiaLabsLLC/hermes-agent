"""The chat turn's wire params read into typed sends: ``runtime.chat.message``, ``runtime.chat.steer`` and
``peer.agent_chat.execute``.

This is the serve's half of a chat send, in its named-calls part beside the lenient ``params`` readers. It reads
each param once (the sibling ``param_readers``), refuses a malformed or self-contradicting one with a typed reason
before anything is written, and hands the chat turn one of its typed sends (``ChatMessageSend``,
``ChatSteerSend``, ``PeerChatSend``); the turn lowers that to argv and runs it (``perform_chat_turn``). It reaches
the chat turn only through its door, ``agent_runtime.chat_turn``.
"""

from __future__ import annotations

from functools import partial
from typing import Any, Callable

from agent_runtime.chat_turn import (
    CHAT_MESSAGE_METHOD,
    CHAT_STEER_METHOD,
    MAX_CLARIFY_TOKEN_LENGTH,
    MAX_INTENT_HINT_LENGTH,
    MAX_MODEL_OVERRIDE_LENGTH,
    MAX_SURFACE_PROMPT_LENGTH,
    MAX_TURN_REQUEST_ID_LENGTH,
    PEER_CHAT_EXECUTE_METHOD,
    ChatMessageSend,
    ChatSend,
    ChatSteerSend,
    ChatTurnInvalid,
    ChatTurnOutcome,
    OperatorFilesInvalid,
    OperatorImagesInvalid,
    OperatorMessageInvalid,
    PeerChatSend,
    chat_send_refusal,
    normalize_files,
    normalize_images,
    normalize_operator_message,
    perform_chat_turn,
)
from agent_runtime.serve import read_flag, read_text
from agent_runtime.serve import publish_params

__layer__ = "lanes"
__all__ = [
    "CHAT_MESSAGE_PARAMS",
    "CHAT_STEER_PARAMS",
    "CHAT_TURN_METHOD_PARAMS",
    "INPUT_MODES",
    "perform_chat_turn_from_params",
    "read_chat_message",
    "read_chat_send",
    "read_chat_steer",
    "read_peer_chat_execute",
]

#: R-C8. Every param key :func:`read_chat_message` reads, sorted, spelled
#: ONCE — this tuple is what :func:`agent_runtime.serve.rpc.serve_rpc.manifest` advertises
#: under ``params``, so the advertisement cannot drift from the code that
#: honours it. A test drives the reader through a recording mapping and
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

#: The same, for :func:`read_chat_steer` — which R-C8 found already whole,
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
publish_params(CHAT_TURN_METHOD_PARAMS)


#: ``runtime.chat.message``'s ``input_mode`` words (RT-CHAT-TURN-INPUT-MODE): how the operator made the message.
INPUT_MODES = ("typed", "voice")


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
    """Validated at the boundary and echoed on the ack; it does not join the turn's events yet (no
    ``--correlation-id`` on the chat verb, a gap ``planned/correlation-id-coverage.md`` owns). A token that fails
    the charset and cap every other verb uses is refused out loud, never repaired."""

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


def _skill_names(params: dict) -> tuple[str, ...]:
    from agent_runtime.chats import turn_skill_names

    try:
        return tuple(turn_skill_names(params.get("skills")))
    except ValueError as error:
        raise ChatTurnInvalid("skills_invalid", str(error)) from error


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
    """The refusals of a send whose params contradict each other, in the order the door has always checked them."""

    if retry_of and not session_id:
        raise ChatTurnInvalid(
            "retry_of_requires_session",
            "invalid params: retry_of names a turn of an existing chat and requires session_id",
        )

    if use_agent_default and (provider or model):
        # The argv handler's own rule (``agent_runtime.chats.requested_chat_model_override``), refused at the
        # boundary: inside the turn it would be an ACCEPTED turn dying as a handler failure.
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

    raw = params.get("max_seconds")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ChatTurnInvalid(
            "max_seconds_invalid",
            "invalid params: max_seconds must be a number when sent",
        )
    max_seconds = float(raw)
    if not (max_seconds > 0):
        raise ChatTurnInvalid(
            "max_seconds_invalid",
            "invalid params: max_seconds must be greater than zero",
        )
    return max_seconds


def _course_credential(params: dict) -> Any:
    """``course_credential`` parsed at the door (an invalid or expired one refuses with
    ``course_authoring``'s own reason); the turn holds it as a turn secret, never on the argv."""

    raw = params.get("course_credential")
    if raw is None:
        return None
    from agent_runtime.course import CourseRefused, parse_credential

    try:
        credential = parse_credential(raw)
    except CourseRefused as exc:
        raise ChatTurnInvalid(exc.reason.value, f"invalid params: {exc}") from None
    if credential.is_expired():
        raise ChatTurnInvalid("course_credential_expired", "invalid params: course credential expired; re-broker it")
    return credential


def _input_mode(params: dict) -> str | None:
    """``input_mode`` when sent (``typed`` / ``voice``), else None: an absent mode is typed and adds no flag."""

    value = params.get("input_mode")
    if value is None:
        return None
    if value not in INPUT_MODES:
        raise ChatTurnInvalid("input_mode_invalid", "invalid params: input_mode is typed or voice")
    return value


def _operator_images(params: dict) -> tuple[Any, ...]:
    try:
        return tuple(normalize_images(params.get("images")))
    except OperatorImagesInvalid as exc:
        raise ChatTurnInvalid(exc.reason, exc.message) from exc


def _operator_files(params: dict) -> tuple[Any, ...]:
    try:
        return tuple(normalize_files(params.get("files")))
    except OperatorFilesInvalid as exc:
        raise ChatTurnInvalid(exc.reason, exc.message) from exc


def read_chat_message(params: dict) -> ChatMessageSend:
    """``runtime.chat.message`` params -> a checked :class:`ChatMessageSend`. Reads exactly
    :data:`CHAT_MESSAGE_PARAMS`, which is what the manifest advertises and what the drift test walks."""

    from agent_runtime.chat_turn import parse_start
    from agent_runtime.chats import request_client_scope

    turn_request_id = _required_text(params, "turn_request_id", limit=MAX_TURN_REQUEST_ID_LENGTH)
    if (turn_request_id != params.get("turn_request_id") or "\0" in turn_request_id
            or " ".join(turn_request_id.split()) != turn_request_id):
        raise _invalid("turn_request_id", "turn_request_id must survive journal encoding unchanged")
    persona_id = _required_text(params, "persona_id", limit=200)
    start = parse_start(params, turn_request_id, persona_id)
    message = _operator_message(params)
    session_id = _text(params, "session_id", limit=200)
    persona_instance_id = _text(params, "persona_instance_id", limit=200)
    title = _text(params, "title", limit=200)
    provider = _text(params, "provider", limit=MAX_MODEL_OVERRIDE_LENGTH)
    model = _text(params, "model", limit=MAX_MODEL_OVERRIDE_LENGTH)
    use_agent_default = _flag(params, "use_agent_default")
    clarify_token = _text(params, "clarify_token", limit=MAX_CLARIFY_TOKEN_LENGTH)
    surface_prompt = _text(params, "surface_prompt", limit=MAX_SURFACE_PROMPT_LENGTH)
    intent_hint = _text(params, "intent_hint", limit=MAX_INTENT_HINT_LENGTH)
    skills = _skill_names(params)
    new_session = _flag(params, "new_session")
    stream = _flag(params, "stream")
    spoken_reply = _flag(params, "prepare_spoken_reply")
    if spoken_reply and not stream:
        raise _invalid("prepare_spoken_reply", "prepare_spoken_reply requires stream")
    correlation_id = _correlation_id(params)
    # D2.04: the interrupted turn this send re-runs (its client_message_id); refused without a root.
    retry_of = _text(params, "retry_of", limit=MAX_TURN_REQUEST_ID_LENGTH)
    # RT-CHAT-TURN-MODEL-AND-REDO: the model THIS turn alone runs on.
    turn_provider = _text(params, "turn_provider", limit=MAX_MODEL_OVERRIDE_LENGTH)
    turn_model = _text(params, "turn_model", limit=MAX_MODEL_OVERRIDE_LENGTH)
    input_mode = _input_mode(params)
    # RT-FU-ETERNIAS-AGENT-CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES: this message cut off the agent's previous reply.
    interrupted = _flag(params, "interrupted")
    _refuse_door_conflicts(
        session_id=session_id, retry_of=retry_of, provider=provider, model=model,
        use_agent_default=use_agent_default, turn_provider=turn_provider, turn_model=turn_model,
    )
    max_seconds = _max_seconds(params)
    # The owner a root this send MINTS is stamped with (RT-CHAT-MESSAGE-MINT-UNSCOPED).
    client_scope = request_client_scope(params)
    images = _operator_images(params)
    files = _operator_files(params)
    return ChatMessageSend(
        turn_request_id=turn_request_id, persona_id=persona_id, message=message, start=start,
        session_id=session_id, persona_instance_id=persona_instance_id, title=title, client_scope=client_scope,
        skills=skills, new_session=new_session, max_seconds=max_seconds, provider=provider, model=model,
        use_agent_default=use_agent_default, clarify_token=clarify_token, surface_prompt=surface_prompt,
        intent_hint=intent_hint, retry_of=retry_of, turn_provider=turn_provider, turn_model=turn_model,
        input_mode=input_mode, interrupted=interrupted, images=images, files=files,
        course_credential=_course_credential(params), stream=stream, prepare_spoken_reply=spoken_reply,
        correlation_id=correlation_id,
    )


def read_chat_steer(params: dict) -> ChatSteerSend:
    """``runtime.chat.steer`` params -> a checked :class:`ChatSteerSend` (reads :data:`CHAT_STEER_PARAMS`)."""

    from agent_runtime.chats import request_client_scope

    turn_request_id = _required_text(params, "turn_request_id", limit=MAX_TURN_REQUEST_ID_LENGTH)
    session_id = _required_text(params, "session_id", limit=200)
    message = _operator_message(params)
    persona_id = _text(params, "persona_id", limit=200)
    persona_instance_id = _text(params, "persona_instance_id", limit=200)
    correlation_id = _correlation_id(params)
    return ChatSteerSend(
        turn_request_id=turn_request_id, session_id=session_id, message=message, persona_id=persona_id,
        persona_instance_id=persona_instance_id, correlation_id=correlation_id,
        client_scope=request_client_scope(params),
    )


def read_peer_chat_execute(params: dict, *, peer_install_id: str) -> PeerChatSend:
    """``peer.agent_chat.execute`` params -> a checked :class:`PeerChatSend`.

    ``peer_install_id`` is a keyword ARGUMENT, never a param: the RPC handler reads it off ``context.caller``, minted
    from an authenticated connection whose HMAC verified against ``gateway/peers.json``, so no key a peer can type
    names a different install. A ``correlation_id`` is correlation, never identity.
    """

    peer_install_id = str(peer_install_id or "").strip()
    if not peer_install_id:
        # Unreachable through the RPC door (its handler refuses a non-peer caller first) and refused anyway.
        raise ChatTurnInvalid(
            "peer_install_unknown",
            "invalid params: a peer-executed chat turn needs an authenticated "
            "peer install, and this connection proved none",
        )
    turn_request_id = _required_text(params, "turn_request_id", limit=MAX_TURN_REQUEST_ID_LENGTH)
    target = _required_text(params, "target", limit=200)
    message = _operator_message(params)
    session_id = _text(params, "session_id", limit=200)
    title = _text(params, "title", limit=200)
    new_session = _flag(params, "new_session")
    correlation_id = _correlation_id(params)
    clarify_token = _text(params, "clarify_token", limit=MAX_CLARIFY_TOKEN_LENGTH)
    return PeerChatSend(
        peer_install_id=peer_install_id, turn_request_id=turn_request_id, target=target, message=message,
        session_id=session_id, title=title, new_session=new_session, max_seconds=_max_seconds(params),
        clarify_token=clarify_token, correlation_id=correlation_id,
    )


_READERS: dict[str, Callable[[dict, str], ChatSend]] = {
    CHAT_MESSAGE_METHOD: lambda params, _peer: read_chat_message(params),
    CHAT_STEER_METHOD: lambda params, _peer: read_chat_steer(params),
    PEER_CHAT_EXECUTE_METHOD: lambda params, peer: read_peer_chat_execute(params, peer_install_id=peer),
}


def read_chat_send(verb: str, params: dict, *, peer_install_id: str | None = None) -> ChatSend:
    """One chat verb's params -> its typed send. Raises ``ChatTurnInvalid`` or ``ConversationOwnerError`` (the boundary answers the latter)."""

    reader = _READERS.get(verb)
    if reader is None:
        raise ChatTurnInvalid("unknown_chat_verb", f"unknown chat verb: {verb}")
    return reader(params, peer_install_id or "")


def perform_chat_turn_from_params(
    params: dict,
    *,
    verb: str,
    spawn: Callable[[str, list[str], str], None] | None,
    caller: Any = None,
    peer_install_id: str | None = None,
) -> ChatTurnOutcome:
    """Read one chat verb's params and hand the send to :func:`perform_chat_turn`; a refused read answers the
    same typed refusal the turn's own checks do. Only ``caller``s at this computer may name a file of it in words."""

    from agent_runtime.chat_media import unmarked
    from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER

    # MUTATION: keep a device's words and test_a_picture_a_device_only_typed_is_not_its_to_fetch lists it.
    if getattr(caller, "kind", None) not in (CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER):
        if isinstance(params.get("message"), str):
            params = {**params, "message": unmarked(params["message"])}
    try:
        send = read_chat_send(verb, params, peer_install_id=peer_install_id)
    except ChatTurnInvalid as exc:
        return chat_send_refusal(exc)
    return perform_chat_turn(send, spawn=spawn)
