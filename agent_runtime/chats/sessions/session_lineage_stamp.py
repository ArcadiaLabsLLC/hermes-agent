"""A cheap "has this chat's native history changed?" stamp over the session store.

Free functions over a session store handle (``upstream_doors.session_store``): its
lineage repository, and the store holder's own read and write connections
(``upstream_doors.session_store_holder``) for the fork-owned table below.

The stamp is a fork-owned table, ``fork_session_revision``, bumped by SQLite
triggers on every ``messages`` INSERT, UPDATE and DELETE. Messages are updated in
place (transcript repair, ``active``/``compacted`` flips, display-order upkeep), so
"max row id + count" is not a sound revision; a trigger sees every writer, upstream
or fork, without a line of upstream code. Plan:
``docs/agent-runtime-harness/planned/sessiondb-lineage-stamp-2026-10-15.md`` (S1).

The schema installs lazily on the first stamp, not on connect. That is sound
because stamps are only ever compared with stamps: the first one is taken after
the triggers exist, so every later write bumps something it covers. If the
triggers or the table go missing (a table rebuild drops triggers; a regenerated
database drops the table), the next stamp reinstalls them under a NEW epoch, so no
stamp taken before the gap can ever equal one taken after it.
"""
from __future__ import annotations


__layer__ = "stores"

REVISION_TABLE = "fork_session_revision"
EPOCH_TABLE = "fork_session_revision_epoch"
TRIGGER_NAMES = (
    "fork_session_revision_insert",
    "fork_session_revision_update",
    "fork_session_revision_delete",
)

_BUMP = (
    f"INSERT INTO {REVISION_TABLE}(session_id, revision) VALUES ({{sid}}, 1) "
    "ON CONFLICT(session_id) DO UPDATE SET revision = revision + 1;"
)

#: Columns upstream derives from the others and maintains by itself (its display
#: triggers and repairs); see :data:`PAYLOAD_COLUMNS`.
DERIVED_COLUMNS = ("display_order", "display_identity", "message_uid")
#: Every other ``messages`` column. An UPDATE bumps unless it changed derived columns
#: only. A column upstream adds later still bumps when written alone; a gate
#: (``test_every_messages_column_is_classified``) reds until it is listed here.
PAYLOAD_COLUMNS = (
    "id", "session_id", "role", "content", "tool_call_id", "tool_calls", "tool_name",
    "effect_disposition", "timestamp", "token_count", "finish_reason", "reasoning",
    "reasoning_content", "reasoning_details", "codex_reasoning_items", "codex_message_items",
    "platform_message_id", "observed", "_compressed_summary", "active", "compacted",
    "api_content", "display_kind", "display_metadata", "absorbed_message_uids",
    "tool_call_uids", "tool_call_uid",
)
_UPDATE_BUMPS_WHEN = "(" + " AND ".join(
    f"new.{c} IS old.{c}" for c in DERIVED_COLUMNS) + ") OR " + " OR ".join(
    f"new.{c} IS NOT old.{c}" for c in PAYLOAD_COLUMNS)

_SCHEMA = (
    f"CREATE TABLE IF NOT EXISTS {REVISION_TABLE} ("
    "session_id TEXT PRIMARY KEY, revision INTEGER NOT NULL)",
    f"CREATE TABLE IF NOT EXISTS {EPOCH_TABLE} ("
    "singleton INTEGER PRIMARY KEY CHECK (singleton = 0), epoch TEXT NOT NULL)",
    f"CREATE TRIGGER IF NOT EXISTS {TRIGGER_NAMES[0]} AFTER INSERT ON messages BEGIN "
    + _BUMP.format(sid="new.session_id") + " END",
    # Both sides of an update: a row moved between sessions changes both. An update
    # that only re-derives display bookkeeping (upstream's own triggers and display
    # repairs, three to four per appended row) is skipped: that write cost is what
    # kept the stamp under its write budget (plan S1).
    f"CREATE TRIGGER IF NOT EXISTS {TRIGGER_NAMES[1]} AFTER UPDATE ON messages WHEN "
    + _UPDATE_BUMPS_WHEN + " BEGIN "
    + _BUMP.format(sid="old.session_id")
    + f" UPDATE {REVISION_TABLE} SET revision = revision + 1 "
    "WHERE session_id = new.session_id AND new.session_id IS NOT old.session_id;"
    f" INSERT OR IGNORE INTO {REVISION_TABLE}(session_id, revision) VALUES (new.session_id, 1); END",
    f"CREATE TRIGGER IF NOT EXISTS {TRIGGER_NAMES[2]} AFTER DELETE ON messages BEGIN "
    + _BUMP.format(sid="old.session_id") + " END",
)

