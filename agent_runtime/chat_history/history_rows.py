"""SessionDB reads for the roster: the session list, one session's row, and the fields it projects.

Separate because it is the package's one SessionDB reader for session rows
(what was said is read through ``thread_reader``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from agent_runtime.upstream_doors import session_record_row, session_store

from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.agents import persona_instance_display_name
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.vocabulary import positive_int
from agent_runtime.chats import recorded_client_scope
from agent_runtime.chat_history.thread_reader import last_line
from agent_runtime.chat_history.text import _safe_display_text
from agent_runtime.chat_history.read_words import (
    CHAT_REDACTION_UNKNOWN,
    canonical_chat_persona_id,
)

__layer__ = "stores"
logger = logging.getLogger(__name__)
__all__ = [
    "ChatFacts",
    "chat_facts",
    "chat_history_row",
    "session_usage",
    "_model_config",
]

_USAGE = ("input_tokens", "output_tokens", "total_tokens", "cache_read_tokens", "cache_write_tokens")


def chat_history_row(
    raw: dict[str, Any],
    *,
    persona_id: str,
    instance_id: str,
    session_id: str,
    session_db: Any | None = None,
    last_words: bool = True,
    facts: Mapping[str, ChatFacts] | None = None,
) -> dict[str, Any]:
    """One chat's row: title, recency, counts, state and the last words said in it. The chat itself is
    read when it is opened, never for its row. ``last_words=False`` leaves them out. ``facts``: :func:`chat_facts` of a
    list's chats, when the caller asked for them together."""

    persona_id = canonical_chat_persona_id(persona_id) or "unknown"
    fact = (chat_facts(session_db, [session_id]) if facts is None else facts).get(session_id) or ChatFacts(session_id)
    said, said_status, stopped = _words_shown_last(session_db, session_id, fact) if last_words else ("", "safe", False)
    preview, preview_status = _safe_display_text(said, fallback="No messages yet.", limit=180)
    stored_title = fact.title or raw.get("title")
    raw_title = safe_assignment_text(stored_title, limit=120)
    title_fallback = "Untitled persona chat" if raw_title else f"{persona_id.replace('_', ' ').strip().title()} chat"
    title, title_status = _safe_display_text(stored_title, fallback=title_fallback, limit=120)
    marks = {"title": title_status, "messages": said_status, "preview": preview_status}
    # A chat that was not read is not certified safe.
    redaction_status = next((word for word in ("would_redact", "redacted", CHAT_REDACTION_UNKNOWN)
                             if word in marks.values()), "safe")
    return {
        "session_id": session_id,
        **({"client_scope": owner} if (owner := recorded_client_scope(raw)) is not None else {}),
        **_channel_origin(raw),
        **_dispatched_from(raw),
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
        "message_count": positive_int(raw.get("message_count"), default=0) if fact.stored is None else fact.stored,
        # The messages a person or the agent wrote in it; absent when they were not counted.
        **({"visible_message_count": fact.visible} if fact.visible is not None else {}),
        # Its last answer was stopped, and nobody wrote after it.
        **({"last_stopped": True} if stopped else {}),
        "created_at": iso_timestamp(raw.get("started_at")),
        "updated_at": iso_timestamp(fact.last_said or raw.get("started_at")),
        "state": "archived" if bool(raw.get("archived")) else "open",
        "redaction_status": redaction_status,
        "active_session_id": fact.tip,
        "runtime_state": "cold",  # ``summary.LiveChats.mark_running`` says ``busy``
    }


def _words_shown_last(db: Any | None, session_id: str, fact: ChatFacts) -> tuple[str, str, bool]:
    """:func:`thread_reader.last_line`, or that this chat was not read: its row stays in the list and says so."""

    try:
        if db is None:
            raise LookupError("no chat store is open")
        # MUTATION: ask it of an empty chat too and test_the_list_asks_each_store_once counts four reads more.
        return last_line(db, session_id, tip=fact.tip, parts=fact.parts) if fact.holds_messages else ("", "safe", False)
    except Exception:  # health: allow BLE001 -- one chat that does not read leaves the others listed
        logger.warning("the last words of chat %s do not read", session_id, exc_info=True)
        return "This chat's messages could not be read.", CHAT_REDACTION_UNKNOWN, False


@dataclass(frozen=True)
class ChatFacts:
    """What a chat's own row does not say of it, over the parts its compressions rotated it into."""

    tip: str  # the part in use
    parts: int = 1
    title: str | None = None  # a compression moves the title to its new part
    stored: int | None = None  # every stored message once; None: the row's own count is right
    visible: int | None = None  # the ones a person or the agent wrote; None: not counted
    last_said: float | None = None
    holds_messages: bool = True


def chat_facts(session_db: Any | None, session_ids: Sequence[str]) -> dict[str, ChatFacts]:
    """:class:`ChatFacts` of the chats *session_ids* (roots) of one store, asked together: only a chat something goes on
    from is looked at by itself. Empty when the store does not read; each chat's last words then say so."""

    if session_db is None or not session_ids:
        return {}
    try:
        return _facts_of(session_db, session_ids)
    except Exception:  # health: allow BLE001 -- a store that does not read leaves the others listed
        logger.warning("the chats of a store could not be counted", exc_info=True)
        return {}


def _facts_of(session_db: Any, session_ids: Sequence[str]) -> dict[str, ChatFacts]:
    from agent_runtime.upstream_doors import session_db_read_all, session_last_message_sql

    continued = {row[0] for row in session_db_read_all(
        session_db, "SELECT DISTINCT parent_session_id FROM sessions WHERE parent_session_id IN "
                    "(SELECT value FROM json_each(?))", [json.dumps(list(session_ids))])}
    tips: dict[str, tuple[str, str | None]] = {}
    parts: dict[str, list[str]] = {}
    for root in session_ids:
        tips[root], parts[root] = (root, None), [root]
        if root in continued:
            tips[root], parts[root] = _parts_of(session_db, root)
    pairs = [[root, part] for root, held in parts.items() for part in held]
    # What a compression copied stands twice, beside a summary: each message counts once.
    # When the chat was last talked in, never when it was opened or left: a list ordered by that moved every chat a
    # person looked at. The list is paged by the same time (``instance_history._history_page``).
    # MUTATION: answer the session's ended_at and test_leaving_a_chat_does_not_move_it_in_the_list reddens.
    counted = {row[0]: row[1:] for row in session_db_read_all(
        session_db, "WITH part AS (SELECT json_extract(value,'$[0]') AS root, json_extract(value,'$[1]') AS id "
        "FROM json_each(?)), said AS (SELECT part.root, COALESCE(message_uid,m.id) AS uid, "
        "role IN ('user','assistant') AND COALESCE(display_kind,'')<>'hidden' AND TRIM(COALESCE(content,''))<>'' AS written "
        "FROM part CROSS JOIN messages m ON m.session_id=part.id WHERE (active=1 OR compacted=1) "
        "AND COALESCE(display_metadata,'') NOT LIKE '%\"model_only\"%'), "
        "counted AS (SELECT root, COUNT(DISTINCT uid) AS stored, COUNT(DISTINCT CASE WHEN written THEN uid END) AS visible "
        "FROM said GROUP BY root) "
        f"SELECT part.root, MAX({session_last_message_sql('part.id')}), COALESCE(stored,0), COALESCE(visible,0) "
        "FROM part LEFT JOIN counted ON counted.root=part.root GROUP BY part.root",
        [json.dumps(pairs)])}
    facts = {}
    for root in session_ids:
        (tip, title), known = tips[root], bool(parts[root])
        last, stored, visible = counted.get(root) or (None, None, None)
        facts[root] = ChatFacts(
            tip, max(1, len(parts[root])), title, stored if len(parts[root]) > 1 else None, visible, last,
            holds_messages=not known or len(parts[root]) > 1 or last is not None or bool(stored))
    return facts


def _parts_of(session_db: Any, root: str) -> tuple[tuple[str, str | None], list[str]]:
    """``((the part in use, its title), every part from it back to *root*)``; no parts for a chat whose chain does not
    lead back, which is then counted as its own row says."""

    try:
        tip = str(session_store(session_db).lineage.resolve_resume_target(root))
    except Exception:
        tip = root
    title, parts, current = None, [], tip
    while current and current not in parts:
        row = session_record_row(session_db, current) or {}
        title = row.get("title") if current == tip and tip != root else title
        parts.append(current)
        if current == root:
            return (tip, title), parts
        current = safe_assignment_text(row.get("parent_session_id"), limit=240)
    return (tip, None), []


def session_usage(session_db: Any, *, root_session_id: str, active_session_id: str) -> dict[str, int]:
    """The tokens a chat spent, each of its parts once; empty when they do not lead back to *root_session_id*."""

    rows, current, seen = [], active_session_id, set()
    while current and current not in seen:
        seen.add(current)
        if not isinstance(row := session_record_row(session_db, current), dict):
            return {}
        rows.append(row)
        if current == root_session_id:
            return {key: sum(positive_int(row.get(key), default=0) for row in rows) for key in _USAGE}
        current = safe_assignment_text(row.get("parent_session_id"), limit=240)
    return {}


def _channel_origin(raw: dict[str, Any]) -> dict[str, str]:
    """``channel_source``, ``channel_key`` and ``channel_sender`` (the name of who wrote first, when the messaging app
    said one) from the session meta ``runtime.channel.message`` stamps
    (RT-CONVERSATION-ROW-CHANNEL-SOURCE); absent on every conversation no channel opened."""

    config = _model_config(raw.get("model_config"))
    origin = {key: safe_assignment_text(config.get(key), limit=200)
              for key in ("channel_source", "channel_key", "channel_sender")}
    return {key: value for key, value in origin.items() if value}


def _dispatched_from(raw: dict[str, Any]) -> dict[str, Any]:
    """``dispatched_from``: the chat that asked for this thread and the agent it belongs to, from the record its maker
    left (``chat_owner.stamp``'s ``asked_by``), so a thread says who sent it and leads back (Eternia
    MC-RELAY-PROVENANCE). Absent on a thread nobody dispatched, or whose asker is gone (a name is never guessed)."""

    asked = _model_config(raw.get("model_config")).get("_dispatched_from")
    asked = asked if isinstance(asked, dict) else {}
    source = safe_assignment_text(asked.get("session_id"), limit=240)
    instance = safe_assignment_text(asked.get("persona_instance_id"), limit=160)
    name = persona_instance_display_name(instance) if source and instance else ""
    if not name:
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
