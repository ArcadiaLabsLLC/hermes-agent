"""Mission-chat request validation and refusal payloads: model override, caller, clarify token.

Separate because every refusal a turn can return before it runs is built here,
from the request alone plus the turn journal.
"""

from __future__ import annotations

from agent_runtime.chat_turn.engine.operator_message import OperatorMessageInvalid, normalize_operator_message

from agent_runtime.vocabulary import emit_json
from agent_runtime.runtime_config import mission_chat_clarify_token_binding
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.chats import safe_chat_model_override_value
from agent_runtime.chats import requested_chat_model_override

__layer__ = "stores"
__all__ = [
    "emit_persona_verb_payload",
    "_invalid_chat_model_override_payload",
    "_missing_chat_message_payload",
    "_mission_chat_caller_refusal",
    "_mission_chat_clarify_request_payload",
    "_requested_turn_model",
]


def _requested_turn_model(args) -> dict[str, object] | None:
    """RT-CHAT-TURN-MODEL-AND-REDO: the model THIS turn alone runs on, or ``None``.

    Folded over the chat's stored override for one turn and never persisted, so the chat, the
    agent and the profile keep their models. Beside a chat-model change it is refused (the same
    rule ``runtime.chat.message`` applies at its door, ``model_override_conflict``)."""
    provider = safe_chat_model_override_value(getattr(args, "turn_provider", None), field="turn_provider")
    model = safe_chat_model_override_value(getattr(args, "turn_model", None), field="turn_model")
    if not provider and not model:
        return None
    if getattr(args, "use_agent_default", False) or getattr(args, "provider", None) or getattr(args, "model", None):
        raise ValueError("turn_provider/turn_model cannot be combined with provider, model or use_agent_default")
    return {"provider": provider, "model": model, "source": "turn"}


def _missing_chat_message_payload() -> dict[str, object]:
    """Refusal for a send that carries no message text.

    One spelling for two call sites: the pre-mint gate and the post-lease check
    that has always owned it."""

    return {"ok": False, "error": "message is required"}


def _invalid_chat_model_override_payload(
    exc: Exception,
    *,
    persona_id: str,
    persona_instance_id: str | None,
    session_id: str | None,
) -> dict[str, object]:
    """Refusal for a provider/model override the caller stated wrongly.

    Built here rather than inline because the same refusal is now reachable
    from TWO points of one turn — the pre-mint gate (no session exists yet, so
    the session fields are honestly null) and the post-``open_chat`` resolve —
    and one envelope with two spellings is how ``error_kind`` drifts."""
    # Function-local: the convention from before lane H1, when this file was
    # exec'd into harness.py's globals. The turn-outcome vocabulary is owned by
    # agent_runtime.chat_turn.engine.mission_chat_outcome; nothing re-spells its values.
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind

    return {
        "ok": False,
        "error_kind": ChatErrorKind.INVALID_CHAT_MODEL_OVERRIDE,
        "error": safe_assignment_text(str(exc), limit=320),
        "persona_instance_id": persona_instance_id,
        "persona_id": persona_id,
        "session_id": session_id,
        "chat_session_id": session_id,
        "next_expected": "choose a valid provider/model id or clear the chat-scoped override; Hermes profile defaults were not changed",
    }


def _mission_chat_caller_refusal(
    args,
    *,
    persona_id: str,
    persona_instance_id: str | None,
) -> dict[str, object] | None:
    """The refusals decidable from the caller's arguments alone, or ``None``.

    Exists so they can run BEFORE a dispatch mints its task-scoped thread: a
    mint is durable (a titled row in Mission Control) and a repoint (the
    instance's default-thread pointer), so a send that was always going to be
    refused must not leave either behind. Both checks are pure functions of
    ``args``, so evaluating them here AND at their original sites is free and
    keeps those sites intact for the explicit-session lane."""

    try:
        normalize_operator_message(getattr(args, "message", None))
    except OperatorMessageInvalid as exc:
        return _invalid_operator_message_payload(exc)
    try:
        requested_chat_model_override(args)
    except ValueError as exc:
        return _invalid_chat_model_override_payload(
            exc,
            persona_id=persona_id,
            persona_instance_id=persona_instance_id,
            session_id=None,
        )
    return None


def _mission_chat_clarify_request_payload(
    chat_result,
    *,
    session_id: str | None,
    persona_instance_id: str | None,
    client_message_id: str | None,
) -> dict[str, object] | None:
    """The turn's ``clarify_request``, with the token that answers it.

    The token is this asking turn's ``client_message_id``: the question itself is already in the turn's journal
    record (``auxiliary_result.clarify``, written with the native commit), so nothing is minted or stored. No
    clarify, no token: the normal path pays nothing."""

    raw = (getattr(chat_result, "raw", None) or {}).get("clarify_request")
    if not isinstance(raw, dict) or not raw:
        # Passed through verbatim: no question asked, nothing to bind.
        return raw
    token = safe_assignment_text(client_message_id, limit=240)
    if not token or not session_id or not mission_chat_clarify_token_binding():
        return dict(raw)
    from agent_runtime.chats import ChatActivity, tell_chat_activity

    tell_chat_activity(session_id, ChatActivity.ASKED, persona_instance_id)
    return {**raw, "clarify_token": token}


def emit_persona_verb_payload(args, data: dict, *, plain: str | None = None) -> None:
    """Hand ONE open-chat / chat-delete / instance-create payload to whoever owns this call's transport.

    Lives here, below ``chat_open``, because ``chat_delete`` and
    ``lifecycle_commands`` (``persona instance create``) route through the same
    seam for their method twins and ``chat_open`` imports ``lifecycle_commands``.

    The exact seam ``_emit_mission_chat_payload`` is for the send lane, one verb
    over, and it exists for the same reason and against the same alternative.
    ``runtime.persona.instance.open_chat`` (plan C1h, ruling R-C5) is an
    IN-PROCESS second door onto this handler, running on a serve's reader loop —
    so the only other way for it to read the row would be
    ``contextlib.redirect_stdout``, which rebinds ``sys.stdout``
    PROCESS-GLOBALLY and would briefly steal the serve's own frame protocol from
    every other thread on it. That argument is written out in full at
    :func:`_emit_mission_chat_payload`; nothing about it is weaker here.

    ``args.payload_sink`` is the seam, and it is absent on every argparse
    Namespace, so the CLI and the serve's argv bridge are untouched: with no
    sink this prints byte-for-byte what each call site printed before.

    ``plain`` is the non-JSON console line; ``None`` keeps the historical
    ``data["error"]``. Deliberately no ``stream`` arm — opening a chat is not a
    turn and has never had one.
    """

    sink = getattr(args, "payload_sink", None)
    if callable(sink):
        sink(data)
        return
    print(emit_json(data) if args.json else (data["error"] if plain is None else plain))


def _invalid_operator_message_payload(exc: OperatorMessageInvalid) -> dict[str, object]:
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind

    if exc.reason == "message_required":
        return _missing_chat_message_payload()
    return {"ok": False, "error_kind": ChatErrorKind.INVALID_REQUEST,
            "reason": exc.reason, "error": exc.message}
