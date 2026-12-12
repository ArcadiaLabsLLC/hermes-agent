"""The shape of one mirror line: role, keys, origin fields, masked text, the codec.

Pure (no process state, no file I/O): the role normalization, the logical
client key, the two origin-field translations (live marker and backfilled
projection row), the session-id-as-filename guard, the per-line secret masking
and text bound, and the line codec (encode / decode). Every other module of the
package reads the line through here.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from agent_runtime.vocabulary import now_iso
from agent_runtime.vocabulary import mask_secret_lines

__layer__ = "policy"


#: Per-line text cap. Matches the ``agent_chat_send`` reply bound so one mirror
#: line can never be larger than the largest reply the lane will hand back.
LIVE_LOG_TEXT_LIMIT = 8000




def _decode_lines(blob: bytes) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw in blob.decode("utf-8", errors="replace").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _iso_or_now(value: Any) -> str:
    text = str(value or "").strip()
    return text or now_iso()


#: Five role words to the three the conversation contract speaks (rule 12:
#: routing is data). Plain literals, not a ``Final`` / ``StrEnum`` vocabulary:
#: ``operator`` / ``agent`` are the contract's words, spelled across
#: ``persona_chat_history``, the launcher and every test, and W0-G5 arm (c)
#: would read each member as a routed word fork-wide (fork-hygiene row, lane R4).
_ROLE_BY_ALIAS: Mapping[str, str] = {
    "user": "operator",
    "operator": "operator",
    "assistant": "agent",
    "agent": "agent",
    "system": "system",
}


def _normalized_role(value: Any) -> str:
    role = str(value or "").strip().lower()
    return _ROLE_BY_ALIAS.get(role, role or "unknown")


def _safe_token(value: Any, *, limit: int) -> str:
    text = str(value or "").strip().replace("\x00", "")
    return text[:limit]


def _logical_client_key(value: Any) -> str:
    """The durable operator-turn identity behind a persisted row's id.

    The runtime's native flush stamps non-user rows ``<client_message_id>:
    <role>:<index>``; the live hooks carry the bare id. Deduping on the raw
    value would let a materialized file and a live append both claim the same
    reply. One spelling, borrowed from the projection that already owns this
    normalization.
    """

    token = _safe_token(value, limit=240)
    if not token:
        return ""
    try:
        from agent_runtime.chats.sessions.persona_chat_history.vocabulary import logical_persona_chat_client_message_id

        return logical_persona_chat_client_message_id(token) or token
    except Exception:  # pragma: no cover - defensive
        return token


def _backfilled_lens_fields(message: dict[str, Any]) -> dict[str, str]:
    return _lens_fields(message.get("lens_episode_id"))


def _backfilled_harness_fields(message: dict[str, Any]) -> dict[str, str]:
    fields: dict[str, str] = {"origin": "harness_delivery"}
    dispatch_id = _safe_token(message.get("delivery_dispatch_id"), limit=200)
    if dispatch_id:
        fields["dispatch_id"] = dispatch_id
    fields["dispatch_state"] = (
        _safe_token(message.get("delivery_state"), limit=40) or "unknown"
    )
    if message.get("delivery_notify_operator"):
        fields["notify_operator"] = "1"
    return fields


def _backfilled_delivery_fields(message: dict[str, Any]) -> dict[str, str]:
    """Mirror-vocabulary origin fields for a row read back from the projection.

    The live path decodes the finish_reason marker directly
    (:func:`_relay_sender_fields`); backfill only ever sees the already-typed
    projection row, so this is the second and last place the two vocabularies
    meet. Keyed on the typed kind (one table), never on prose.
    """

    from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
        PERSONA_HARNESS_DELIVERY_KIND,
        PERSONA_LENS_EPISODE_KIND,
    )

    by_kind = {
        PERSONA_HARNESS_DELIVERY_KIND: _backfilled_harness_fields,
        PERSONA_LENS_EPISODE_KIND: _backfilled_lens_fields,
    }
    translate = by_kind.get(_safe_token(message.get("kind"), limit=64))
    return {} if translate is None else translate(message)


def _lens_fields(episode_id: Any) -> dict[str, str]:
    """A Lens Episode's forged opening row: the watcher sent it, never the operator."""

    from agent_runtime.chats.sessions.persona_chat_history.vocabulary import PERSONA_LENS_EPISODE_KIND

    fields: dict[str, str] = {"origin": PERSONA_LENS_EPISODE_KIND}
    token = _safe_token(episode_id, limit=200)
    if token:
        fields["episode_id"] = token
    return fields


def _delivery_marker_fields(delivery: Any) -> dict[str, str]:
    fields: dict[str, str] = {"origin": "harness_delivery"}
    if delivery.dispatch_id:
        fields["dispatch_id"] = _safe_token(delivery.dispatch_id, limit=200)
    # `or "unknown"` to match the backfill path exactly. The two
    # vocabularies are deliberately identical — that is what makes a
    # backfilled line and a live one indistinguishable to a consumer — so a
    # fallback on one side and not the other is a real divergence, however
    # unreachable it looks today.
    fields["dispatch_state"] = _safe_token(delivery.state, limit=40) or "unknown"
    if delivery.notify_operator:
        fields["notify_operator"] = "1"
    return fields


def _lens_marker_fields(lens: Any) -> dict[str, str]:
    return _lens_fields(lens.episode_id)


def _sender_marker_fields(sender: Any) -> dict[str, str]:
    fields: dict[str, str] = {}
    if sender.persona_id:
        fields["relay_sender_persona_id"] = _safe_token(sender.persona_id, limit=160)
    if sender.instance_id:
        fields["relay_sender_instance_id"] = _safe_token(sender.instance_id, limit=160)
    return fields


def _relay_sender_fields(relay_marker: Any) -> dict[str, str]:
    """Origin fields for an incoming row, decoded from its finish_reason marker.

    Three non-operator origins ride that one column, and ALL are invisible in the
    mirror without this. A relayed teammate message reads as the operator — the
    attribution defect the conversation projection carries ``relay_sender_*`` to
    avoid — and a forged dispatch DELIVERY or a Lens Episode's forged opening row
    reads as the operator too, which is worse here than in the UI: the mirror's
    whole purpose is machine consumption, and a head agent grepping a teammate's
    thread would attribute the runtime's own message to the human, with nothing
    in the line to say otherwise.

    Kept as ONE helper over one column rather than three: the marker vocabularies
    are mutually exclusive by construction (``relay_policy`` owns them all), so
    the decoders are one table tried in order, the first that parses wins.
    """

    if not relay_marker:
        return {}
    try:
        from agent_runtime.running_work import (
            parse_harness_delivery_marker,
            parse_lens_episode_marker,
            parse_relay_sender_marker,
        )

        decoders = (
            (parse_harness_delivery_marker, _delivery_marker_fields),
            (parse_lens_episode_marker, _lens_marker_fields),
            (parse_relay_sender_marker, _sender_marker_fields),
        )
        for parse, fields_of in decoders:
            decoded = parse(relay_marker)
            if decoded is not None:
                return fields_of(decoded)
    except Exception:  # pragma: no cover - defensive
        return {}
    return {}


def _safe_session_token(value: Any) -> str:
    token = _safe_token(value, limit=240)
    # A session id becomes a FILENAME here. Anything path-shaped is refused
    # rather than sanitized: the ids this lane mints are
    # ``persona_chat_<handle>_<hex>``, so a value carrying a separator is not a
    # session id we should be mirroring in the first place.
    if not token or any(ch in token for ch in ('/', '\\', ':', '*', '?', '"', '<', '>', '|')):
        return ""
    if token in {".", ".."}:
        return ""
    return token


def _mirror_text(value: Any) -> str:
    text = str(value or "").replace("\x00", " ")
    text = mask_secret_lines(text.replace("\r\n", "\n").replace("\r", "\n"))
    normalized = "\n".join(line.rstrip() for line in text.split("\n")).strip()
    if len(normalized) > LIVE_LOG_TEXT_LIMIT:
        # Truncation must be visible, never silent — same posture as the
        # persisted-transcript cap.
        normalized = normalized[:LIVE_LOG_TEXT_LIMIT].rstrip() + " … [truncated]"
    return normalized


def _encode(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)
