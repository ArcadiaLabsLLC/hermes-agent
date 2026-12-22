"""The journal's reads — one element list, one record, a session's records, the in-flight scans.

Read-only: each goes through ``records._safe_record`` / ``_safe_elements`` so a
caller sees the bounded projection, never raw journal contents, and every record's
``state`` read off its ended word or its chat's root lease (``states.turn_state``).
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token

from agent_runtime.chat_turn.engine.mission_chat_turns.records import _safe_elements, _safe_record
from agent_runtime.chat_turn.engine.mission_chat_turns.states import INFLIGHT_TURN_STATES, TURN_FACT_STOPPED, TurnResolution, _record_state, turn_state
from agent_runtime.chat_turn.engine.mission_chat_turns.storage import _iter_session_files, _read_session, _read_session_map

__layer__ = "stores"


def mission_chat_turn_elements(
    *,
    session_id: str | None,
    client_message_id: str | None,
) -> list[dict[str, Any]]:
    return session_turn_elements(session_id=session_id)(client_message_id)


def session_turn_elements(*, session_id: str | None) -> Callable[[str | None], list[dict[str, Any]]]:
    """One read of the session's journal, answering :func:`mission_chat_turn_elements` per turn.

    For a reader that asks about many turns of one chat (the curated transcript): it
    parsed the whole journal file once PER TURN, 318 times for the owner's Neko chat on
    2026-11-23 (1.8 s of a 4.8 s read,
    RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT)."""

    session_key = safe_assignment_text(session_id, limit=240)
    session = _read_session(session_key) if session_key else {}

    def elements(client_message_id: str | None) -> list[dict[str, Any]]:
        message_key = safe_assignment_text(client_message_id, limit=240)
        record = session.get(message_key) if message_key else None
        if not isinstance(record, dict):
            return []
        return _safe_elements(record.get("elements"))

    return elements


def mission_chat_turn_record(
    *,
    session_id: str | None,
    client_message_id: str | None,
    origin_for=None,
) -> dict[str, Any] | None:
    session_key = safe_assignment_text(session_id, limit=240)
    message_key = safe_assignment_text(client_message_id, limit=240)
    if not session_key or not message_key:
        return None
    session = _read_session(session_key)
    record = session.get(message_key)
    if not isinstance(record, dict):
        return None
    return _safe_record(record, client_message_id=message_key, root_busy=_busy_if(message_key == _newest_key(session), record),
                        origin_for=origin_for if message_key == client_message_id else None)


def mission_chat_turn_records(
    *,
    origin_for=None,
    session_id: str | None,
) -> list[dict[str, Any]]:
    session_key = safe_assignment_text(session_id, limit=240)
    if not session_key:
        return []
    raw_session = _read_session(session_key)
    if not isinstance(raw_session, dict):
        return []
    records: list[dict[str, Any]] = []
    newest = _newest_key(raw_session)
    for message_key, record in raw_session.items():
        if not isinstance(record, dict):
            continue
        safe_key = safe_assignment_text(message_key, limit=240)
        if not safe_key:
            continue
        safe_record = _safe_record(record, client_message_id=safe_key, root_busy=_busy_if(message_key == newest, record),
                                   origin_for=origin_for if message_key == safe_key else None)
        if safe_record is not None:
            records.append(safe_record)
    # C8 replay order: turn START, not `updated_at` settle time — a long turn
    # that settles after a quick later one must not replay after it (F17 seam
    # d). `started_at` is stamped at write-ahead; records that predate the
    # anchor fall back to their settle time (pre-C8 behavior, honest fallback).
    return sorted(
        records,
        key=lambda item: (
            str(item.get("started_at") or item.get("updated_at") or ""),
            str(item.get("client_message_id") or ""),
        ),
    )


def _replay_key(record: dict[str, Any], message_key: str) -> tuple[str, str]:
    """The order :func:`mission_chat_turn_records` replays in: turn start, else settle time, then id."""
    return (str(record.get("started_at") or record.get("updated_at") or ""), message_key)


def _root_busy(record: dict[str, Any]) -> bool:
    """Whether a turn holds the record's chat root lease now; a probe that fails reads as busy."""

    root = safe_assignment_text(record.get("root_chat_session_id") or record.get("active_session_id"), limit=240)
    if not root:
        return False
    try:
        from agent_runtime.chats import chat_root_is_busy

        return chat_root_is_busy(root, probe_owner="journal-read")
    except Exception:
        return True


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


def newest_mission_chat_turn_record(*, session_id: str | None, settled: bool = False) -> dict[str, Any] | None:
    """The chat's newest turn record (replay order), bounded and safe, else ``None``.

    ``settled``: the newest turn that stored an ended word, i.e. the one before the turn being run now."""

    session_key = safe_assignment_text(session_id, limit=240)
    newest = _newest_of(_read_session(session_key), settled=settled) if session_key else None
    safe_key = safe_assignment_text(newest[0], limit=240) if newest else None
    return _safe_record(newest[1], client_message_id=safe_key, root_busy=_busy_if(True, newest[1])) if safe_key else None


def newest_turn_record_per_chat(*, strict: bool = False) -> list[dict[str, Any]]:
    """Each chat's newest turn record, bounded and safe, with its root id as ``session_id``.

    One walk of the journal files (``strict``: a file that cannot be read raises instead of being
    skipped, for a reader that must not call a short answer complete). A record that predates the
    root metadata reports no chat and is left out."""

    rows: list[dict[str, Any]] = []
    for path in _iter_session_files():
        newest = _newest_of(_read_session_map(path, strict=strict))
        safe_key = safe_assignment_text(newest[0], limit=240) if newest else None
        record = _safe_record(newest[1], client_message_id=safe_key, root_busy=_busy_if(True, newest[1])) if safe_key else None
        root = safe_assignment_text(newest[1].get("root_chat_session_id") or newest[1].get("active_session_id"),
                                    limit=240) if newest else None
        if record is not None and root:
            rows.append({**record, "session_id": root})
    return rows


def turn_record_by_client_message_id(client_message_id: str | None) -> dict[str, Any] | None:
    """The one turn record with this ``client_message_id`` in any chat, with its root id as ``session_id``."""

    message_key = safe_assignment_text(client_message_id, limit=240)
    if not message_key:
        return None
    for path in _iter_session_files():
        session = _read_session_map(path)
        record = session.get(message_key)
        if not isinstance(record, dict):
            continue
        root = safe_assignment_text(record.get("root_chat_session_id") or record.get("active_session_id"), limit=240)
        safe = _safe_record(record, client_message_id=message_key, root_busy=_busy_if(message_key == _newest_key(session), record))
        if safe is not None and root:
            return {**safe, "session_id": root}
    return None


def is_turn_message(message_id: str, client_message_ids: frozenset[str]) -> bool:
    """Whether a native row belongs to one of these turns: its exact ID or any colon prefix of it."""
    return message_id in client_message_ids or any(
        message_id[:index] in client_message_ids
        for index, char in enumerate(message_id) if char == ":"
    )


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


def root_turn_activity(root: str) -> list[tuple[float, str, bool]]:
    """Strict, read-only version of the running-work journal read for one known chat: each turn's start, state and
    whether a person put it down (stopped it, or dismissed its notice).

    No migration, text, inferred state, retention window or global settled-row limit.
    """
    from agent_runtime.chat_turn.engine.mission_chat_turns.storage import _session_file_path
    from agent_runtime.vocabulary import parse_iso_utc

    activity = []
    session = _read_session_map(_session_file_path(root), strict=True)
    newest = _newest_key(session)
    for key, record in session.items():
        if not isinstance(record, dict) or record.get("root_chat_session_id", root) != root:
            raise ValueError("invalid turn record")
        started = parse_iso_utc(record.get("started_at") or record.get("updated_at") or "")
        if started is None:
            raise ValueError("invalid turn time")
        activity.append((started.timestamp(), _record_state(record) or turn_state(
            record, root_busy=key == newest and _root_busy(record)),
            record.get(TURN_FACT_STOPPED) is True or record.get("resolution") == TurnResolution.DISMISS))
    return activity


def running_work_turn_rows(
    *, settled_states: frozenset[str], settled_since: float, settled_limit: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(in flight, settled)`` in ONE journal walk: :func:`inflight_turn_rows`' rows in its order, and
    the records in ``settled_states`` that settled at or after ``settled_since`` (epoch), newest first, at
    most ``settled_limit``.

    ``running_work``'s ended rows (RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE): a record's
    ``updated_at`` is its settle stamp once it leaves the in-flight set. A record with no readable
    stamp is not listed as settled. One walk, because the projection is polled and the walk reads
    every session file.
    """

    from agent_runtime.vocabulary import parse_iso_utc

    def _recent(row: dict[str, Any]) -> bool:
        stamp = parse_iso_utc(safe_assignment_text(row.get("updated_at"), limit=80))
        return stamp is not None and stamp.timestamp() >= settled_since

    inflight: list[dict[str, Any]] = []
    settled: list[dict[str, Any]] = []
    for row in _projected_turn_rows(lambda record: _record_state(record) in settled_states | {None}):
        if row.get("state") in INFLIGHT_TURN_STATES:
            inflight.append(row)
        elif row.get("state") in settled_states and _recent(row):
            settled.append(row)
    inflight.sort(key=lambda item: (str(item.get("started_at") or item.get("updated_at") or ""),
                                    str(item.get("client_message_id") or "")))
    settled.sort(key=lambda item: (str(item.get("updated_at") or ""), str(item.get("client_message_id") or "")),
                 reverse=True)
    return inflight, settled[: max(0, int(settled_limit))]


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
