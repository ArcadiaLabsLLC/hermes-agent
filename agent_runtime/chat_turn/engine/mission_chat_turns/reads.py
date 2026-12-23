"""The journal's reads — one element list, one record, a session's records, the in-flight scans.

Read-only: each goes through ``records._safe_record`` / ``_safe_elements`` so a
caller sees the bounded projection, never raw journal contents, and every record's
``state`` read off its ended word or its chat's root lease (``states.turn_state``).
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.vocabulary import safe_assignment_text

from agent_runtime.chat_turn.engine.mission_chat_turns.records import _safe_record
from agent_runtime.chat_turn.record.turn_states import INFLIGHT_TURN_STATES, _record_state
from agent_runtime.chat_turn.engine.mission_chat_turns.storage import _iter_session_files, _read_session_map, _root_busy

__layer__ = "stores"


def _replay_key(record: dict[str, Any], message_key: str) -> tuple[str, str]:
    """The order :func:`mission_chat_turn_records` replays in: turn start, else settle time, then id."""
    return (str(record.get("started_at") or record.get("updated_at") or ""), message_key)


def _busy_if(newest: bool, record: dict[str, Any]) -> Callable[[], bool] | None:
    """The lease probe for the chat's newest record, else none (an older record is never a running turn's)."""
    return (lambda: _root_busy(record)) if newest else None


def _newest_key(session: dict[str, Any]) -> str | None:
    """The key of the chat's newest record in replay order: the only one a running turn can own."""
    newest = _newest_of(session)
    return newest[0] if newest else None


def _newest_of(session: dict[str, Any], *, settled: bool = False) -> tuple[str, dict[str, Any]] | None:
    rows = [(key, record) for key, record in session.items()
            if isinstance(record, dict) and not (settled and not _record_state(record))]
    return max(rows, key=lambda row: _replay_key(row[1], str(row[0]))) if rows else None


def inflight_turn_rows() -> list[dict[str, Any]]:
    """Every in-flight turn RECORD across every session, bounded and safe.

    Read-only, torn/unreadable files skipped, every record passed through
    ``_safe_record``. The ``session_id`` carried on each row is the record's own
    root/active id, so a record predating that metadata reports an empty session
    rather than a fabricated one.

    Ordered by turn start (``started_at``, falling back to ``updated_at``) so
    the oldest in-flight work sorts first, matching the C8 replay ordering
    ``mission_chat_turn_records`` already uses.
    """

    return sorted(
        (row for row in _projected_turn_rows(lambda record: not _record_state(record))
         if row.get("state") in INFLIGHT_TURN_STATES),
        key=lambda item: (
            str(item.get("started_at") or item.get("updated_at") or ""),
            str(item.get("client_message_id") or ""),
        ),
    )


def _projected_turn_rows(keep) -> list[dict[str, Any]]:
    """Every journal record ``keep`` accepts, bounded and safe, with its root/active ``session_id``."""

    rows: list[dict[str, Any]] = []
    for path in _iter_session_files():
        session = _read_session_map(path)
        newest = _newest_key(session)
        for message_key, record in session.items():
            if not isinstance(record, dict):
                continue
            if not keep(record):
                continue
            safe_key = safe_assignment_text(message_key, limit=240)
            if not safe_key:
                continue
            safe_record = _safe_record(record, client_message_id=safe_key, root_busy=_busy_if(message_key == newest, record))
            if safe_record is None:
                continue
            # Elements are the turn's projected message content; the projection
            # only needs identity + timing, and carrying them would put chat
            # text on a HUD wire that has no reader for it.
            safe_record.pop("elements", None)
            safe_record["session_id"] = safe_assignment_text(
                record.get("root_chat_session_id") or record.get("active_session_id"),
                limit=240,
            )
            rows.append(safe_record)
    return rows


def all_mission_chat_turn_records() -> list[dict[str, Any]]:
    """Every turn record across every session file, bounded and safe (the audit read).

    RT-TURN-AUDIT-ENTRY: ``chat_verbs.turn_audit`` filters these by persona instance or chat. A
    session file's stem is a one-way digest, so the filter runs on record metadata, never on file
    names. Read-only; a torn or unreadable file is skipped, never repaired.
    """

    rows: list[dict[str, Any]] = []
    for path in _iter_session_files():
        session = _read_session_map(path)
        newest = _newest_key(session)
        for message_key, record in session.items():
            if not isinstance(record, dict):
                continue
            safe_key = safe_assignment_text(message_key, limit=240)
            safe = _safe_record(record, client_message_id=safe_key, root_busy=_busy_if(message_key == newest, record)) if safe_key else None
            if safe is not None:
                rows.append(safe)
    return rows
