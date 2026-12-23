"""SessionDB reads for the roster: the session list, one session's row, and the fields it projects.

Separate because it is the package's one SessionDB reader for session rows
(what was said is read through ``thread_reader``).
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import json
import logging
from typing import Any

from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.agents import persona_instance_display_name
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.vocabulary import positive_int
from agent_runtime.chats import recorded_client_scope
from agent_runtime.chat_history.thread_reader import last_line
from agent_runtime.chat_history.text import _safe_display_text
from agent_runtime.chat_settings import CHAT_MODEL_OVERRIDE_CONFIG_KEY
from agent_runtime.chat_history.read_words import (
    CHAT_REDACTION_UNKNOWN,
    canonical_chat_persona_id,
)

__layer__ = "stores"
logger = logging.getLogger(__name__)
__all__ = [
    "chat_history_row",
    "_model_config",
    "persisted_persona_instance_id",
]


def chat_history_row(
    raw: dict[str, Any],
    *,
    persona_id: str,
    instance_id: str,
    session_id: str,
    session_db: Any | None = None,
    last_words: bool = True,
) -> dict[str, Any]:
    """One chat's row: title, recency, counts, state, model, usage and the last words said in it. The chat itself is
    read when it is opened, never for its row. ``last_words=False`` leaves them out."""

    persona_id = canonical_chat_persona_id(persona_id) or "unknown"
    try:
        from agent_runtime.chats import native_lineage_summary

        lineage = native_lineage_summary(session_db, session_id)
    except Exception:
        lineage = {"active_session_id": session_id, "continuation_depth": 0}
    said, said_status, stopped = _words_shown_last(
        session_db, session_id, lineage["active_session_id"]) if last_words else ("", "safe", False)
    preview, preview_status = _safe_display_text(said, fallback="No messages yet.", limit=180)
    lineage_aggregate = chat_lineage_aggregate(
        session_db,
        root_session_id=session_id,
        active_session_id=lineage["active_session_id"],
    )
    stored_title = lineage_aggregate.get("title") or raw.get("title")
    raw_title = safe_assignment_text(stored_title, limit=120)
    title_fallback = "Untitled persona chat" if raw_title else f"{persona_id.replace('_', ' ').strip().title()} chat"
    title, title_status = _safe_display_text(stored_title, fallback=title_fallback, limit=120)
    marks = {"title": title_status, "messages": said_status, "preview": preview_status}
    # A chat that was not read is not certified safe.
    redaction_status = next((word for word in ("would_redact", "redacted", CHAT_REDACTION_UNKNOWN)
                             if word in marks.values()), "safe")
    would_redact = {label: status for label, status in marks.items() if status == "would_redact"}
    return {
        "session_id": session_id,
        **({"client_scope": owner} if (owner := recorded_client_scope(raw)) is not None else {}),
        **_channel_origin(raw),
        **_dispatched_from(raw, session_db),
        "persona_id": persona_id,
        # The instance that holds the chat, or empty for none: never the agent's hidden copy
        # ``personainst_<persona>``, which nothing mints any more and no row holds
        # (RT-FU-THE-LAST-READERS-THAT-GUESS-AN-AGENTS-HIDDEN-COPY-NAME-ASK-FOR-ITS-PLACED-INSTANCE).
        # MUTATION: fall back to persona_instance_id_for(persona_id) and
        # test_a_history_row_with_no_instance_names_no_hidden_copy reddens.
        "persona_instance_id": safe_assignment_text(instance_id, limit=160) or "",
        "title": title,
        "last_message_preview": preview,
        # Every STORED message across the lineage once (tool steps and results too), not the rows the chat shows.
        "message_count": lineage_aggregate.get(
            "message_count", positive_int(raw.get("message_count"), default=0)
        ),
        # The messages a person or the agent wrote in it; absent when they were not counted.
        **({"visible_message_count": count} if (count := lineage_aggregate.get("visible_message_count")) is not None
           else {}),
        # Its last answer was stopped, and nobody wrote after it.
        **({"last_stopped": True} if stopped else {}),
        "created_at": iso_timestamp(raw.get("started_at")),
        "updated_at": iso_timestamp(
            lineage_aggregate.get("last_active") or raw.get("started_at")
        ),
        "state": "archived" if bool(raw.get("archived")) else "open",
        "redaction_status": redaction_status,
        **({"would_redact": would_redact} if would_redact else {}),
        **token_usage_fields({**raw, **lineage_aggregate}),
        **_history_model_fields(raw, session_id),
        "root_chat_session_id": session_id,
        "active_session_id": lineage["active_session_id"],
        "runtime_state": "cold",  # ``summary.LiveChats.mark_running`` says ``busy``
        "continuation_depth": lineage["continuation_depth"],
    }


def _words_shown_last(db: Any | None, session_id: str, tip: str) -> tuple[str, str, bool]:
    """:func:`thread_reader.last_line`, or that this chat was not read: its row stays in the list and says so."""

    try:
        if db is None:
            raise LookupError("no chat store is open")
        return last_line(db, session_id, tip=tip)
    except Exception:  # health: allow BLE001 -- one chat that does not read leaves the others listed
        logger.warning("the last words of chat %s do not read", session_id, exc_info=True)
        return "This chat's messages could not be read.", CHAT_REDACTION_UNKNOWN, False


def chat_lineage_aggregate(
    session_db: Any | None,
    *,
    root_session_id: str,
    active_session_id: str,
) -> dict[str, Any]:
    """Aggregate usage/activity exactly once across root→compression tip."""

    if session_db is None:
        return {}
    from agent_runtime.upstream_doors import session_db_read_all, session_last_message_sql

    current = active_session_id
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    while current and current not in seen:
        seen.add(current)
        try:
            row = session_record_row(session_db, current)
        except Exception:
            return {}
        if not isinstance(row, dict):
            return {}
        rows.append(row)
        if current == root_session_id:
            break
        current = safe_assignment_text(row.get("parent_session_id"), limit=240)
    if not rows or current != root_session_id:
        return {}
    result: dict[str, Any] = {}
    for key in (
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "message_count",
    ):
        result[key] = sum(positive_int(row.get(key), default=0) for row in rows)
    parts = json.dumps([row["id"] for row in rows])
    # When the chat was last talked in, never when it was opened or left: a list ordered by that moved every chat a
    # person looked at. The list is paged by the same time (``instance_history._history_page``).
    # MUTATION: answer row["ended_at"] and test_leaving_a_chat_does_not_move_it_in_the_list reddens.
    ((latest,),) = session_db_read_all(
        session_db, f"SELECT MAX({session_last_message_sql('value')}) FROM json_each(?)", [parts])
    result["last_active"] = iso_timestamp(latest)
    # What a compression copied stands twice, beside a summary: each message counts once.
    ((stored, written),) = session_db_read_all(
        session_db, "SELECT COUNT(DISTINCT uid), COUNT(DISTINCT CASE WHEN written THEN uid END) FROM (SELECT "
        "COALESCE(message_uid,id) AS uid, role IN ('user','assistant') AND COALESCE(display_kind,'')<>'hidden' AND "
        "TRIM(COALESCE(content,''))<>'' AS written FROM messages WHERE session_id IN (SELECT value FROM json_each(?)) "
        "AND (active=1 OR compacted=1) AND COALESCE(display_metadata,'') NOT LIKE '%\"model_only\"%')", [parts])
    result["visible_message_count"] = written
    if len(rows) > 1:
        # A compression moves the title to its new part.
        # MUTATION: skip this and test_authority_compressed_chat's list row is the old part's.
        result["message_count"], result["title"] = stored, rows[0].get("title")
    return result


def _history_model_fields(raw, session_id):
    from agent_runtime.chat_settings import effective_chat_config

    config = _model_config(raw.get("model_config"))
    effective = effective_chat_config(session_id, config)
    if effective is not config:
        raw = dict(raw, model_config=effective, provider=None, model=None)
    fields = _chat_model_fields(raw)
    return {**fields, **_cache_policy_fields(raw, fields)}


def _cache_policy_fields(raw: dict[str, Any], model_fields=None) -> dict[str, Any]:
    """Emit the session's prompt-cache policy so the Launcher can render an
    honest freshness/expiry indicator (see agent_runtime.providers.cache_policy).

    Provider/model are resolved the same way the token label picks its effective
    identity: a chat-scoped model override wins over the session's own record.
    """
    from agent_runtime.providers import resolve_cache_policy

    if model_fields is None:
        model_fields = _chat_model_fields(raw)
    provider = model_fields.get("effective_provider") or safe_assignment_text(
        raw.get("provider"), limit=220
    ) or None
    model = model_fields.get("effective_model") or safe_assignment_text(
        raw.get("model"), limit=220
    ) or None
    policy = resolve_cache_policy(
        provider=provider,
        model=model,
        api_mode=safe_assignment_text(raw.get("api_mode"), limit=60) or None,
        base_url=safe_assignment_text(raw.get("base_url"), limit=400) or None,
    )
    return policy.as_snapshot_fields()


def _chat_model_fields(raw: dict[str, Any]) -> dict[str, Any]:
    model_config = _model_config(raw.get("model_config"))
    override = model_config.get(CHAT_MODEL_OVERRIDE_CONFIG_KEY)
    if not isinstance(override, dict):
        override = {}
    provider = safe_assignment_text(override.get("provider"), limit=220) or None
    model = safe_assignment_text(override.get("model"), limit=220) or None
    fallback_provider = safe_assignment_text(raw.get("provider"), limit=220) or None
    fallback_model = safe_assignment_text(raw.get("model"), limit=220) or None
    if not (provider or model or fallback_provider or fallback_model):
        return {}
    return {
        "chat_provider": provider,
        "chat_model": model,
        "chat_model_scope": "mission_control_chat_session" if provider or model else None,
        "chat_model_is_default": not bool(provider or model),
        "effective_provider": provider or fallback_provider,
        "effective_model": model or fallback_model,
    }


def _channel_origin(raw: dict[str, Any]) -> dict[str, str]:
    """``channel_source``, ``channel_key`` and ``channel_sender`` (the name of who wrote first, when the messaging app
    said one) from the session meta ``runtime.channel.message`` stamps
    (RT-CONVERSATION-ROW-CHANNEL-SOURCE); absent on every conversation no channel opened."""

    config = _model_config(raw.get("model_config"))
    origin = {key: safe_assignment_text(config.get(key), limit=200)
              for key in ("channel_source", "channel_key", "channel_sender")}
    return {key: value for key, value in origin.items() if value}


def _dispatched_from(raw: dict[str, Any], session_db: Any | None) -> dict[str, Any]:
    """``dispatched_from``: the chat that asked for this thread (``_dispatched_from.requested_by_session``)
    and the agent it belongs to — a relay's target thread says who sent it (Eternia MC-RELAY-PROVENANCE),
    from the producer's record, never from ``requested_by`` prose. Absent on a thread nobody dispatched,
    or when the asking chat cannot be read (a name is never guessed)."""

    lineage = _model_config(raw.get("model_config")).get("_dispatched_from")
    source = safe_assignment_text(lineage.get("requested_by_session"), limit=240) if isinstance(lineage, dict) else ""
    if not source or session_db is None:
        return {}
    try:
        source_row = session_record_row(session_db, source)
    except Exception:
        return {}
    if not isinstance(source_row, dict):
        return {}
    instance = persisted_persona_instance_id(source_row)
    name = persona_instance_display_name(instance) if instance else ""
    if not instance or not name:
        return {}
    return {"dispatched_from": {"session_id": source, "persona_instance_id": instance, "display_name": name}}


def _model_config(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            decoded = json.loads(value)
        except Exception:
            return {}
        if isinstance(decoded, dict):
            return decoded
    return {}


def persisted_persona_instance_id(raw: dict[str, Any]) -> str | None:
    """Read the session's authoritative owning instance binding.

    Modern Mission Control sessions persist this in ``model_config``. It must
    outrank persona inference from a display prompt or session-id shape: prompts
    legitimately contain the complete persona system prompt, and placement ids
    such as ``personainst_neko_supervisor_agent_f6f7a51b`` are intentionally not
    reducible to a bare persona id without the instance registry.
    """

    return safe_assignment_text(
        _model_config(raw.get("model_config")).get("persona_instance_id"),
        limit=160,
    )


def token_usage_fields(raw: dict[str, Any]) -> dict[str, int]:
    input_tokens = positive_int(raw.get("input_tokens"), default=0)
    output_tokens = positive_int(raw.get("output_tokens"), default=0)
    total_tokens = positive_int(raw.get("total_tokens"), default=0)
    if total_tokens == 0 and (input_tokens or output_tokens):
        total_tokens = input_tokens + output_tokens
    # Cache split (Launcher contract): ``input_tokens`` is already the UNCACHED,
    # full-price input (canonical usage subtracts cache reads/writes; see
    # agent/usage_pricing.CanonicalUsage). Forwarding the cache buckets lets the
    # Launcher show a cache hit % and a full-price count so operators can tell a
    # warm cache from a stale one that is being re-billed at full rate. The
    # session DB already accumulates these columns per API call — this projection
    # simply stops dropping them at the snapshot boundary.
    cache_read_tokens = positive_int(raw.get("cache_read_tokens"), default=0)
    cache_write_tokens = positive_int(raw.get("cache_write_tokens"), default=0)
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cache_read_tokens": cache_read_tokens,
        "cache_write_tokens": cache_write_tokens,
    }
