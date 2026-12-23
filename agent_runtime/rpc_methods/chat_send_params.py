"""``peer.agent_chat.execute``'s wire params read into its typed send.

The serve's half of a paired install's ask, in its named-calls part beside the lenient ``params`` readers. It reads each
param once (the sibling ``param_readers``), refuses a malformed one with a typed reason before anything is written, and
answers the send ``agent_requests.accept_peer_request`` runs.
"""

from __future__ import annotations

from functools import partial

from agent_runtime.turn_requests import MAX_CLARIFY_TOKEN_LENGTH, MAX_TURN_REQUEST_ID_LENGTH, ChatTurnInvalid
from agent_runtime.chat_media import OperatorMessageInvalid, normalize_operator_message
from agent_runtime.turn_run import PeerChatSend
from agent_runtime.serve_methods import read_flag, read_text

__layer__ = "lanes"
__all__ = ["read_peer_chat_execute"]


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
