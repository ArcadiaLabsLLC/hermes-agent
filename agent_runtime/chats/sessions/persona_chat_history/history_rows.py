"""SessionDB reads for the roster: the session list, one session's row, and the fields it projects.

Separate because it is the package's one SessionDB reader for session rows
(what was said is read through ``thread_reader``).
"""

from __future__ import annotations

from agent_runtime.chat_media import outward_preview
from agent_runtime.upstream_doors import conversation_messages, session_record_row
from persistence.conversation.messages import ConversationRequest

import json
from typing import Any

from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import persona_instance_display_name
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.vocabulary import positive_int
from agent_runtime.chats.sessions.conversation_owner import recorded_client_scope
from agent_runtime.chats.sessions.persona_chat_durability import MINT_STUB_PROMPT_PREFIX, is_mint_stub_prompt
from agent_runtime.chats.sessions.persona_chat_history.thread_reader import chat_lines
from agent_runtime.chats.sessions.persona_chat_history.text import INTERNAL_SCAFFOLDING_MARKERS, _safe_display_text
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    CHAT_READ_FAILED,
    CHAT_READ_UNAVAILABLE,
    CHAT_REDACTION_UNKNOWN,
    DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    _CHAT_MODEL_OVERRIDE_CONFIG_KEY,
    canonical_chat_persona_id,
)

__layer__ = "stores"
__all__ = [
    "_get_session_row",
    "chat_history_row",
    "_infer_persona_id",
    "_model_config",
    "_persona_chat_candidate_sort_key",
    "list_chat_sessions",
    "persisted_persona_instance_id",
]


def list_chat_sessions(
    db: Any,
    *,
    limit: int,
    include_children: bool,
    source: str | None = None,
    exclude_sources: list[str] | None = None,
    order_by_last_active: bool = False,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """One page of SessionDB rows; ``order_by_last_active`` picks WHICH rows, never their emitted order."""
    from persistence.conversation.sessions import SessionOrder, SessionQuery, SessionWindow

    query = SessionQuery(
        sources=(source,) if source else None,
        exclude_sources=tuple(exclude_sources or ()),
        include_children=include_children,
        order=SessionOrder.LAST_ACTIVE if order_by_last_active else SessionOrder.STARTED_AT,
        include_archived=True,
    )
    try:
        entries = db.sessions.list_sessions(query, SessionWindow(limit=limit, offset=offset))
        return [entry.as_list_row() for entry in entries]
    except Exception:
        return []


def _session_rows_by_id(db: Any, session_ids: list[str], *, project_tips: bool) -> list[dict[str, Any]] | None:
    """Exactly ``session_ids``' rows in ``list_sessions_rich``'s projection, or ``None`` when ``db`` is not a
    SessionDB this can read that way (the caller then walks pages as before).

    Fork-side, beside the upstream store rather than in it (rule: leave upstream alone): the same
    columns the list query projects (``s.*``, the resolved system prompt, the preview, ``last_active``),
    through the store's own row shaper, compression-tip projection and unread stamp, for the snapshot
    frame's pins (RT-FU-THE-AGENT-LIST-REBUILD-RE-READS-EVERY-CHAT-WORD-BY-WORD-EACH-TIME). Hidden rows
    stay out, as every list leaves them out. The frame test pins these rows equal to the full walk's.
    """

    # A store the doors cannot read raises inside them; the ``except`` below answers ``None``.
    try:
        from agent_runtime.upstream_doors import (
            session_db_list_row, session_db_read_all, session_list_columns_sql, session_store_holder,
        )

        session_store_holder(db).flush_for_read()
        marks = ", ".join("?" for _ in session_ids)
        rows = session_db_read_all(
            db,
            "SELECT s.*, COALESCE(sp.prompt, s.system_prompt) AS _system_prompt_resolved, "
            f"{session_list_columns_sql('s')} "
            "FROM sessions s LEFT JOIN system_prompts sp ON sp.hash = s.system_prompt_hash "
            f"WHERE s.id IN ({marks}) AND s.hidden = 0",
            list(session_ids),
        )
        sessions = [session_db_list_row(row) for row in rows]
        if project_tips:
            from persistence.sqlite.conversation._store.session_list import project_compression_tips

            sessions = project_compression_tips(session_store_holder(db), sessions, False)
        from persistence.sqlite.conversation._store.sessions import session_unread

        for session in sessions:
            session["unread"] = session_unread(session)
        return sessions
    except Exception:
        return None


def _get_session_row(db: Any, session_id: str) -> dict[str, Any] | None:
    try:
        raw = session_record_row(db, session_id)
    except Exception:
        return None
    return raw if isinstance(raw, dict) else None


def chat_history_row(
    raw: dict[str, Any],
    *,
    persona_id: str,
    instance_id: str,
    session_id: str,
    session_db: Any | None = None,
    message_tail: int = DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    transcript: bool = True,
) -> dict[str, Any]:
    """One chat's row. ``transcript=False`` is the agent-list frame's row: the session row only
    (title, recency, counts, state, model, usage) and the chat's dispatch deliveries off their
    markers, with no transcript read and ``messages`` empty (owner ruling 2026-11-23, "Yes, titles
    only"; RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT). The
    transcript loads when the chat is opened (``runtime.persona.chat.history``)."""

    persona_id = canonical_chat_persona_id(persona_id) or "unknown"
    preview, preview_status = _safe_display_text(
        outward_preview(raw.get("preview")),
        fallback="No messages yet.",
        redacted_fallback="Preview hidden by redaction boundary",
        limit=180,
    )
    # What was said, read once: its tail is ``messages`` and its length ``visible_message_count``, beside
    # SessionDB's stored-row ``message_count`` (RT-CHAT-VISIBLE-MESSAGE-COUNT).
    # MUTATION: read the transcript whatever ``transcript`` says and
    # test_a_frame_chat_row_reads_no_transcript reddens.
    if transcript:
        curated, messages_status, messages_unread = _lines(session_db, session_id)
        messages = curated[-max(1, message_tail):]
        deliveries = None
    else:
        # The verdict then covers the title and preview this row carries, and nothing unread.
        curated, messages_status, messages_unread, messages = [], "safe", None, []
        from agent_runtime.chats.sessions.persona_chat_history.deliveries import chat_dispatch_deliveries

        deliveries = chat_dispatch_deliveries(session_db, session_id)
    active_session_id = session_id
    try:
        from agent_runtime.upstream_doors import session_store

        active_session_id = session_store(session_db).lineage.resolve_resume_target(session_id)
    except Exception:
        pass
    try:
        from agent_runtime.chats.sessions.persona_chat_continuity import native_lineage_summary
        from agent_runtime.chats.sessions.persona_chat_continuity.runtime_registry import persona_chat_runtime_observer

        registry = persona_chat_runtime_observer()
        lineage = native_lineage_summary(session_db, session_id)
        runtime = (
            registry.observation(session_id, owning_process=True)
            if registry is not None
            else {
                "runtime_state": "unknown",
                "runtime_observer_id": "external_cli",
            }
        )
    except Exception:
        lineage = {"active_session_id": active_session_id, "continuation_depth": 0}
        runtime = {
            "runtime_state": "unknown",
            "runtime_observer_id": "external_cli",
        }
    lineage_aggregate = chat_lineage_aggregate(
        session_db,
        root_session_id=session_id,
        active_session_id=lineage["active_session_id"],
    )
    stored_title = lineage_aggregate.get("title") or raw.get("title")
    raw_title = safe_assignment_text(stored_title, limit=120)
    title_fallback = "Untitled persona chat" if raw_title else _fallback_title(raw, persona_id=persona_id)
    title, title_status = _safe_display_text(stored_title, fallback=title_fallback, limit=120)
    _statuses = {title_status, preview_status, messages_status}
    redaction_status = (
        "would_redact"
        if "would_redact" in _statuses
        else "redacted"
        if "redacted" in _statuses
        # An unread transcript cannot be certified safe. Without this branch the
        # fold fell through to "safe" — a redaction verdict over content that
        # was never loaded. Launcher readers test for exactly 'redacted' /
        # 'unsafe' with a safe fallback, so this value degrades to "render
        # normally" (over an empty body) rather than misrendering anything.
        else CHAT_REDACTION_UNKNOWN
        if CHAT_REDACTION_UNKNOWN in _statuses
        else "safe"
    )
    would_redact = {
        label: status
        for label, status in {
            "title": title_status,
            "preview": preview_status,
            "messages": messages_status,
        }.items()
        if status == "would_redact"
    }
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
        # Every STORED message across the lineage once (user, assistant tool-call steps,
        # tool results), not the rows the chat shows.
        "message_count": lineage_aggregate.get(
            "message_count", positive_int(raw.get("message_count"), default=0)
        ),
        # The operator/agent rows the transcript shows; absent when it was not read.
        **({"visible_message_count": len(curated)} if transcript and messages_unread is None else {}),
        # The frame row's banner source: present only on a transcript-free row whose markers read.
        **({"dispatch_deliveries": deliveries} if deliveries is not None else {}),
        "created_at": iso_timestamp(raw.get("started_at")),
        "updated_at": iso_timestamp(
            lineage_aggregate.get("last_active")
            or raw.get("last_active")
            or raw.get("ended_at")
            or raw.get("started_at")
        ),
        "state": "archived" if bool(raw.get("archived")) else "open",
        "redaction_status": redaction_status,
        **({"would_redact": would_redact} if would_redact else {}),
        # Additive, and present ONLY when the tail could not be read. Its
        # absence is the healthy path, byte-for-byte as before; its presence is
        # what stops an empty ``messages`` list reading as an empty chat.
        **({"messages_unavailable": messages_unread} if messages_unread else {}),
        **token_usage_fields({**raw, **lineage_aggregate}),
        **_history_model_fields(raw, session_id),
        "messages": messages,
        "root_chat_session_id": session_id,
        "active_session_id": lineage["active_session_id"],
        "runtime_state": runtime.get("runtime_state", "unknown"),
        "last_runtime_transition": runtime.get("last_runtime_transition"),
        "runtime_observer_id": runtime.get("runtime_observer_id"),
        "runtime_observed_at": runtime.get("runtime_observed_at"),
        "continuation_depth": lineage["continuation_depth"],
        "last_resumed_at": runtime.get("last_resumed_at"),
    }


def _lines(db: Any | None, session_id: str) -> tuple[list[dict[str, Any]], str, dict[str, Any] | None]:
    """``thread_reader.chat_lines`` and ``None``, or why the chat was not read."""

    if db is None:
        return [], CHAT_REDACTION_UNKNOWN, {
            "error_kind": CHAT_READ_UNAVAILABLE,
            "detail": "no SessionDB is bound for this runtime, so this chat's transcript was never read"}
    try:
        return *chat_lines(db, session_id), None
    except Exception as exc:
        return [], CHAT_REDACTION_UNKNOWN, {
            "error_kind": CHAT_READ_FAILED, "detail": safe_assignment_text(f"{type(exc).__name__}: {exc}", limit=240)}


def chat_lineage_aggregate(
    session_db: Any | None,
    *,
    root_session_id: str,
    active_session_id: str,
) -> dict[str, Any]:
    """Aggregate usage/activity exactly once across root→compression tip."""

    if session_db is None:
        return {}
    from agent_runtime.upstream_doors import session_db_read_all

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
    activity = [
        iso_timestamp(
            row.get("last_active") or row.get("ended_at") or row.get("started_at")
        )
        for row in rows
    ]
    # Some SessionDB implementations omit computed activity fields from
    # ``get_session``. Only in that case derive a fallback from durable message
    # timestamps; an explicit session activity value remains authoritative.
    if not any(row.get("last_active") or row.get("ended_at") for row in rows):
        try:
            native_messages = conversation_messages(
                session_db, active_session_id, ConversationRequest(include_lineage=True))
        except Exception:
            native_messages = []
        activity.extend(
            iso_timestamp(
                message.get("created_at")
                or message.get("timestamp")
                or message.get("time")
                or message.get("updated_at")
            )
            for message in native_messages or []
            if isinstance(message, dict)
        )
    if len(rows) > 1:
        # A compression moves the title to its new part and copies the last messages there beside a summary; the part
        # keeps no activity stamp. MUTATION: skip this and test_authority_compressed_chat's list row is the old part's.
        parts = [row["id"] for row in rows]
        ((result["message_count"], latest),) = session_db_read_all(
            session_db, "SELECT COUNT(DISTINCT COALESCE(message_uid,id)), MAX(timestamp) FROM messages "
            f"WHERE session_id IN ({','.join('?' * len(parts))}) AND (active=1 OR compacted=1) "
            "AND COALESCE(display_metadata,'') NOT LIKE '%\"model_only\"%'", parts)
        result["title"] = rows[0].get("title")
        activity.append(iso_timestamp(latest))
    result["last_active"] = max((item for item in activity if item), default=None)
    return result


def _history_model_fields(raw, session_id):
    from agent_runtime.chats.sessions.persona_chat_session import effective_chat_config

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
    override = model_config.get(_CHAT_MODEL_OVERRIDE_CONFIG_KEY)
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
    """``channel_source`` / ``channel_key`` from the session meta ``runtime.channel.message`` stamps
    (RT-CONVERSATION-ROW-CHANNEL-SOURCE); absent on every conversation no channel opened."""

    config = _model_config(raw.get("model_config"))
    origin = {key: safe_assignment_text(config.get(key), limit=200) for key in ("channel_source", "channel_key")}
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
    # MUTATION: answer {} here and test_a_relayed_thread_names_who_sent_it reddens (run 2026-11-12).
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


def _persona_chat_candidate_sort_key(
    candidate: tuple[dict[str, Any], PersonaInstance, str]
) -> tuple[bool, str, str]:
    raw, _instance, session_id = candidate
    created_at = iso_timestamp(raw.get("started_at"))
    return (created_at is not None, created_at or "", session_id)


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


def _infer_persona_id(raw: dict[str, Any], *, session_id: str) -> str | None:
    """The chat's persona: the ownership the mint writes to ``model_config``, else the session-id prefix.

    The stored system prompt is the turn's, not an ownership field; the old mint placeholder is read
    only for a legacy row that carries neither (MUTATION: drop the model_config read and a chat whose
    id names no persona and whose prompt was built loses its owner).
    """

    owned = _model_config(raw.get("model_config")).get("persona_id")
    if isinstance(owned, str) and (persona := canonical_chat_persona_id(owned)):
        return persona
    prefix = "persona_chat_personainst_"
    if session_id.startswith(prefix):
        return _persona_token_from_chat_session_tail(session_id[len(prefix) :])
    prefix = "persona_chat_"
    if session_id.startswith(prefix):
        value = session_id[len(prefix) :]
        value = value.removeprefix("personainst_")
        return _persona_token_from_chat_session_tail(value)
    system_prompt = safe_assignment_text(raw.get("system_prompt"), limit=240)
    if is_mint_stub_prompt(system_prompt):
        return canonical_chat_persona_id(system_prompt[len(MINT_STUB_PROMPT_PREFIX) :])
    return None


def _persona_token_from_chat_session_tail(value: str) -> str | None:
    token = safe_assignment_token(value)
    if not token:
        return None
    parts = token.rsplit("_", 1)
    if len(parts) == 2 and len(parts[1]) == 12 and all(ch in "0123456789abcdef" for ch in parts[1].lower()):
        token = parts[0]
    return canonical_chat_persona_id(token)


def _fallback_title(raw: dict[str, Any], *, persona_id: str) -> str:
    preview, status = _safe_display_text(outward_preview(raw.get("preview")), fallback="", limit=80)
    if status == "safe" and preview and not any(marker in preview for marker in INTERNAL_SCAFFOLDING_MARKERS):
        return preview
    label = persona_id.replace("_", " ").strip().title() if persona_id else "Persona"
    return f"{label} chat"
