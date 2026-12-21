"""A turn's outcome, read from its terminal payload: refusal class, ``fix_hint``, summary and row ids.

The turn's END event (``chat_turn_presence``, ``persona_chat.turn_ended``) carries these fields, and the queued-send
runner, the messaging bridge and the Work executor read them; Eternia reads a turn's end from the event journal by
cursor. The mission-chat journal owns what a turn did; this module only reads its payload, the free text redacted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__layer__ = "stores"

__all__ = ["TurnOutcome", "outcome_from_payload"]

_MAX_TEXT_CHARS = 2000


@dataclass(frozen=True)
class TurnOutcome:
    """What the turn's terminal payload says, normalized."""

    session_id: str | None = None
    turn_id: str | None = None
    refusal_class: str | None = None
    fix_hint: str | None = None
    summary: str | None = None
    #: The answer was "accepted and queued" (a busy root): the turn has not run yet.
    queued: bool = False
    # From the turn's validated terminal payload, never from request argv or
    # the persona's current/default chat pointer (which may name a sibling).
    persona_instance_id: str | None = None
    persona_id: str | None = None
    #: The turn's ``provider_refusal`` block (``ProviderRefusal.as_dict()`` on its terminal
    #: payload), copied redacted by :func:`_refusal_block`; ``None`` when the turn ended on none.
    provider_refusal: dict[str, Any] | None = None
    #: The root chat the turn ran in, as the turn resolved it (its payload's ``root_chat_session_id``).
    root_chat_session_id: str | None = None
    #: The ids the history read gives the turn's stored person row and reply row (its payload's).
    person_row_id: str | None = None
    reply_row_id: str | None = None


def outcome_from_payload(data: Any) -> TurnOutcome:
    """The turn's outcome read from its terminal payload; empty for anything that is not a dict."""

    return _outcome_from(data) if isinstance(data, dict) else TurnOutcome()


def _outcome_from(data: dict[str, Any]) -> TurnOutcome:
    error = data.get("error")
    envelope = error if isinstance(error, dict) else {}
    refusal = _settle_text(data.get("error_kind")) or _settle_text(envelope.get("code"))
    if refusal is None and data.get("ok") is False:
        refusal = _settle_text(data.get("code"))
    fix_hint = (
        _settle_text(data.get("fix_hint"))
        or _settle_text(envelope.get("hint"))
        or (_settle_text(data.get("next_expected")) if refusal else None)
    )
    summary = _settle_text(data.get("summary")) or _settle_text(envelope.get("message"))
    if summary is None and isinstance(error, str):
        summary = _settle_text(error)
    return TurnOutcome(
        session_id=_settle_text(data.get("session_id")) or _settle_text(data.get("root_chat_session_id")),
        turn_id=_settle_text(data.get("turn_id")),
        refusal_class=refusal,
        fix_hint=_scrubbed(fix_hint),
        summary=_scrubbed(summary),
        queued=data.get("queued") is True,
        persona_instance_id=_settle_text(data.get("persona_instance_id")),
        persona_id=_settle_text(data.get("persona_id")),
        provider_refusal=_refusal_block(data.get("provider_refusal")),
        root_chat_session_id=_settle_text(data.get("root_chat_session_id")),
        person_row_id=_settle_text(data.get("person_row_id")),
        reply_row_id=_settle_text(data.get("reply_row_id")),
    )


#: The block's free text: a provider error can carry a key in either, so each passes ``_scrubbed``.
_REFUSAL_FREE_TEXT = ("message", "repair_hint")
#: Relative to the moment the payload was built, so stale once stored; ``reset_at`` stays, raw.
_REFUSAL_NOT_STORED = frozenset({"resets_in_seconds"})


def _refusal_block(block: Any) -> dict[str, Any] | None:
    """The terminal payload's ``provider_refusal`` (its one owner is ``ProviderRefusal.as_dict()``),
    COPIED, never rebuilt: the free text redacted, a field whose redaction
    fails dropped (fail closed), ``resets_in_seconds`` left out; the codes pass as they are."""

    if not isinstance(block, dict) or not block:
        return None
    copied: dict[str, Any] = {}
    for key, value in block.items():
        if key in _REFUSAL_NOT_STORED:
            continue
        if key in _REFUSAL_FREE_TEXT:
            # MUTATION: store ``value`` raw and test_a_refusal_message_holding_a_key_is_stored_redacted reddens.
            value = _scrubbed(value if isinstance(value, str) else None)
            if value is None:
                continue
        copied[key] = value
    return copied


def _scrubbed(value: str | None) -> str | None:
    """Redact free text before it reaches the turn's END event.

    ``summary`` / ``fix_hint`` are free text a provider error can carry a key in, and the END event is durable in the
    event journal. A safety boundary, so ``force=True``, and fail CLOSED: if redaction itself fails the text is
    dropped, never written raw.
    """

    if value is None:
        return None
    try:
        from agent.redact import redact_sensitive_text

        return _settle_text(redact_sensitive_text(value, force=True, redact_url_credentials=True))
    except Exception:
        return None


def _settle_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned[:_MAX_TEXT_CHARS] if cleaned else None
