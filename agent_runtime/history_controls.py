"""Native, revision-pinned history previews, the receipted undo, redo and atomic prefix branches.

Fork-owned, over upstream's storage door: every verb takes the store handle that
``persistence_assembly.open_persistence(profile_scope())`` returns (or its bound store, or a
``hermes_state.SessionDB`` stand-in, which keeps that handle) and works on the SQLite backend's
holder with the conversation store's own functions. It is not a second transcript store.

Undo runs upstream's user-turn rewind: ``plan_user_turn_rewind``, then ``rewind_in_transaction``
with the plan's active-id and target-content pins, the write upstream's own ``/retry`` admission
uses; the payload digest and the operation receipt share that transaction. Redo and branch keep
the digest (``history_digest`` / ``lineage_history_digest``) for verbs upstream does not have.
Upstream PR candidate: "a receipt and a payload pin on ``rewind_user_turn``".
"""
from __future__ import annotations

import hashlib
import json
import time

from ._upstream_doors import is_session_store, session_store_holder

__layer__ = "stores"


class HistoryControlError(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def store_holder(store):
    """The SQLite holder behind ``store`` (``_upstream_doors.session_store_holder``)."""
    return session_store_holder(store)


def is_store(store) -> bool:
    """Whether a holder is reachable behind ``store`` (a fake or absent store is not)."""
    return is_session_store(store)


def _encode(row) -> dict:
    # Native message rows include binary payloads (for example token caches).
    # Tag their lossless representation rather than dropping them from the pin.
    return {key: {"sqlite_blob": value.hex()} if isinstance(value, bytes) else value
            for key, value in dict(row).items()}


def history_digest(conn, session_id: str) -> str:
    """Pin payloads as well as row membership; metadata changes are conservative."""
    rows = [_encode(row) for row in conn.execute(
        "SELECT * FROM messages WHERE session_id = ? AND active = 1 ORDER BY id", (session_id,))]
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _display_rows(conn, lineage: list[str]):
    """The lineage's display-eligible rows (live plus compaction-archived), by id."""
    return conn.execute(
        f"SELECT * FROM messages WHERE session_id IN ({', '.join('?' for _ in lineage)}) "
        "AND (active = 1 OR compacted = 1) ORDER BY id", tuple(lineage)).fetchall()


def lineage_history_digest(conn, lineage: list[str]) -> str:
    """Pin a branch source: every session of the compression lineage, in order, with its display rows.

    A tip rotated by compression ends the old tip (the writer guard refuses it) and
    adds a session to the lineage (a different digest), so neither branches a moved history.
    """
    payload = [[session_id, [_encode(row) for row in _display_rows(conn, [session_id])]] for session_id in lineage]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _tool_ids(row) -> tuple[list[str], list[str]]:
    """``(call ids this row makes, call id this row answers)``, by the pairing key replay uses."""
    from agent.message_sanitization import coalesce_tool_call_id

    if row["role"] == "tool":
        answered = coalesce_tool_call_id({"id": row["tool_call_id"]})
        return [], [answered] if answered else []
    try:
        calls = json.loads(row["tool_calls"] or "[]")
    except (TypeError, ValueError):
        calls = []
    made = [coalesce_tool_call_id(call) for call in calls if isinstance(call, dict)]
    return [call_id for call_id in made if call_id], []


def _pairs_whole(prefix, rest) -> bool:
    """No result in the prefix without its call; no call in it whose result was left behind."""
    made, answered = set(), set()
    for row in prefix:
        calls, results = _tool_ids(row)
        made.update(calls)
        answered.update(results)
    later = {call_id for row in rest for call_id in _tool_ids(row)[1]}
    return answered <= made and not ((made - answered) & later)


def check_history_digest(conn, session_id: str, expected: str | None) -> None:
    if expected is not None and history_digest(conn, session_id) != expected:
        raise HistoryControlError("history_changed")


def write_history_receipt(conn, receipt: tuple[str, str] | None) -> None:
    if receipt is not None:
        # The receipt and mutation share a transaction. Never overwrite an old
        # operation with different evidence, even after a lost acknowledgement.
        key, value = receipt
        existing = conn.execute("SELECT value FROM state_meta WHERE key = ?", (key,)).fetchone()
        if existing is not None:
            raise HistoryControlError("operation_already_applied")
        conn.execute("INSERT INTO state_meta(key, value) VALUES (?, ?)", (key, value))


def resume_tip(store, session_id: str) -> str:
    """The compression tip a resume of ``session_id`` lands on."""
    from persistence.sqlite.conversation._store.messages import resolve_resume_session_id

    return resolve_resume_session_id(store_holder(store), session_id)


def update_meta(store, key: str, update) -> str:
    """Atomically transform one metadata value across threads and processes."""
    holder = store_holder(store)

    def apply(conn):
        row = conn.execute("SELECT value FROM state_meta WHERE key = ?", (key,)).fetchone()
        value = update(row[0] if row else None)
        holder.set_meta(key, value, cursor=conn.cursor())
        return value
    return holder._execute_write(apply)


def get_resume_message_watermark(store, session_id: str) -> int:
    """Durable upper bound for a display read, including compression ancestors."""
    from persistence.sqlite.conversation._store.messages import _resume_lineage_ids

    holder = store_holder(store)
    session_ids = _resume_lineage_ids(holder, session_id)
    return int(holder._read_one(
        f"SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id IN ({','.join('?' for _ in session_ids)})",
        tuple(session_ids))[0])


def display_history_through(store, session_id: str, through_row_id: int) -> list[dict]:
    """The lineage's deduped display history (row ids on) as it stood at row *through_row_id*.

    The bound drops later rows BEFORE dedupe, so output written after a recovery position can
    neither appear nor displace a copy inside it. It lives here, not as a keyword on upstream's
    ``read_conversation``, whose signature a worker's ``RuntimeSessionStore`` mirrors.
    """
    from persistence.sqlite.conversation._store.messages import (
        _dedupe_display_generations, _fetch_conversation_rows, _resume_lineage_ids, _rows_to_conversation,
    )

    holder = store_holder(store)
    rows = [row for row in _fetch_conversation_rows(  # display set: the clause is ignored
        holder, _resume_lineage_ids(holder, session_id), "", with_session_id=False, with_compacted=True)
        if row["id"] <= through_row_id]
    return _rows_to_conversation(holder, _dedupe_display_generations(holder, rows, drop_removed=True),
        session_id=session_id, include_ancestors=True, repair_alternation=False, include_row_ids=True)


def history_control_snapshot(store, session_id: str) -> dict:
    """References and revision only; the native rows retain all message bytes."""
    with store_holder(store)._read_ctx() as conn:
        row = conn.execute("SELECT rewind_count FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return {"revision": history_digest(conn, session_id),
                "ids": [r[0] for r in conn.execute(
                    "SELECT id FROM messages WHERE session_id = ? AND active = 1 ORDER BY id", (session_id,))],
                "high_water": conn.execute("SELECT MAX(id) FROM messages WHERE session_id = ?", (session_id,)).fetchone()[0],
                "rewind_count": row[0] or 0}


def _check_rewind_redo(conn, session_id: str, snapshot: dict, boundary: int) -> str:
    """Reject intervening turns, rewinds, compaction and archived payload edits."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,))]
    count = conn.execute("SELECT rewind_count FROM sessions WHERE id = ?", (session_id,)).fetchone()
    original = set(snapshot["ids"])
    active = [r["id"] for r in rows if r["active"]]
    if (not count or count[0] != snapshot["rewind_count"] + 1
            or (rows[-1]["id"] if rows else None) != snapshot["high_water"]
            or active != [i for i in snapshot["ids"] if i < boundary]):
        raise HistoryControlError("history_changed")
    restored = [_encode({**row, "active": 1}) for row in rows if row["id"] in original]
    digest = hashlib.sha256(json.dumps(restored, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    if digest != snapshot["revision"]:
        raise HistoryControlError("history_changed")
    return history_digest(conn, session_id)


def preview_rewind_redo(store, session_id: str, snapshot: dict, boundary: int) -> str:
    with store_holder(store)._read_ctx() as conn:
        return _check_rewind_redo(conn, session_id, snapshot, boundary)


def redo_rewind(store, session_id: str, *, snapshot: dict, boundary: int,
                expected_history_digest: str, operation_receipt: tuple[str, str]) -> None:
    """Reactivate exactly one reviewed rewind, atomically with its receipt."""
    from persistence.sqlite.conversation._store.messages import (
        _active_transcript_counts, _check_transcript_write_guards,
    )

    holder = store_holder(store)

    def apply(conn):
        _check_transcript_write_guards(holder, conn, session_id, None,
            reject_active_turn_lease=True, reject_active_compression_lock=True)
        check_history_digest(conn, session_id, expected_history_digest)
        _check_rewind_redo(conn, session_id, snapshot, boundary)
        conn.executemany("UPDATE messages SET active = 1 WHERE session_id = ? AND id = ?",
                         [(session_id, i) for i in snapshot["ids"] if i >= boundary])
        messages, tools = _active_transcript_counts(conn, session_id)
        conn.execute("UPDATE sessions SET message_count = ?, tool_call_count = ? WHERE id = ?",
                     (messages, tools, session_id))
        write_history_receipt(conn, operation_receipt)
    holder._execute_write(apply)


# Upstream's rewind pin refusals (``rewind_in_transaction`` raises a bare RuntimeError with one of them).
_PIN_REFUSALS = (
    "active transcript changed before the rewind could be persisted",
    "rewind target changed before it could be persisted",
)


def rewind_user_turn(store, session_id: str, user_ordinal: int, *,
                     expected_history_digest: str | None = None,
                     operation_receipt: tuple[str, str] | None = None) -> int:
    """Undo: upstream's pinned user-turn rewind (``require_retryable``; active ids and target content),
    with ``operation_receipt`` written in the rewind's own transaction. ``expected_history_digest``
    (the previewed ``history_control_revision``) is checked in that transaction too: upstream's pins
    do not see an in-place edit of an EARLIER row, the digest does. Returns the rows rewound.
    ``HistoryControlError`` ``history_changed`` when a pin moved, ``target_unavailable`` when the
    turn is gone."""
    from persistence.sqlite.conversation._store.mutation_transcript import rewind_in_transaction
    from persistence.sqlite.conversation._store.rewind import (
        RewindTargetUnavailableError, plan_user_turn_rewind,
    )

    holder = store_holder(store)
    try:
        plan = plan_user_turn_rewind(holder, session_id, user_ordinal, require_retryable=True)
    except RewindTargetUnavailableError as exc:
        raise HistoryControlError("target_unavailable") from exc
    except RuntimeError as exc:
        if type(exc) is RuntimeError:  # the planner's warm/durable or identity refusal
            raise HistoryControlError("history_changed") from exc
        raise

    def apply(conn):
        check_history_digest(conn, session_id, expected_history_digest)
        _, rewound, _, replacement_id = rewind_in_transaction(
            holder, conn, session_id, plan.target_row_id,
            preserve_compaction_handoff=plan.scaffold is not None,
            expected_active_ids=plan.expected_active_ids, expected_target_content=plan.expected_target_content)
        if plan.scaffold is not None and not isinstance(replacement_id, int):
            raise HistoryControlError("history_changed")  # the handoff was not retained: roll back
        write_history_receipt(conn, operation_receipt)
        return len(rewound)

    try:
        return holder._execute_write(apply)
    except HistoryControlError:
        raise
    except ValueError as exc:  # target vanished / changed role under us
        raise HistoryControlError("target_unavailable") from exc
    except RuntimeError as exc:
        if type(exc) is RuntimeError and str(exc) in _PIN_REFUSALS:
            raise HistoryControlError("history_changed") from exc
        raise


def archived_history_message_ids(store, session_id: str) -> list[str]:
    """Only identity columns for rewind archives; never reload message bodies."""
    from persistence.sqlite.conversation._store.messages import _resume_lineage_ids

    holder = store_holder(store)
    lineage = _resume_lineage_ids(holder, session_id)
    with holder._read_ctx() as conn:
        return [row[0] for row in conn.execute(
            "SELECT platform_message_id FROM messages WHERE session_id IN ("
            + ", ".join("?" for _ in lineage)
            + ") AND active = 0 AND COALESCE(compacted, 0) = 0 AND platform_message_id IS NOT NULL",
            tuple(lineage))]


def history_control_revision(store, session_id: str) -> str:
    with store_holder(store)._read_ctx() as conn:
        return history_digest(conn, session_id)


def branch_history_revision(store, session_id: str) -> str:
    """The pin a branch preview hands to :func:`branch_before_message`: the whole compression lineage."""
    from persistence.sqlite.conversation._store.messages import _resume_lineage_ids, resolve_resume_session_id

    holder = store_holder(store)
    lineage = _resume_lineage_ids(holder, resolve_resume_session_id(holder, session_id))
    with holder._read_ctx() as conn:
        return lineage_history_digest(conn, lineage)


def branch_before_message(
    store, session_id: str, target_message_id: int, *, child_session_id: str,
    expected_history_digest: str, operation_receipt: tuple[str, str],
    model_config: dict, title: str, after_reply: bool = False,
) -> str:
    """Clone the exact visible prefix of a chat into a new chat in ONE transaction.

    ``session_id`` is the chat root. Its compression lineage (root -> live tip) is
    resolved here, and the prefix is the lineage's DISPLAY rows — compaction-archived
    ones included, deduped as every display projection dedupes — cut by display
    position before the target (after it for ``after_reply``), so a tool call and its
    result stay together even when compression cloned one of them into a later
    session. The target may sit in any session of the lineage. Rows are cloned live
    and uncompressed; no source session gets a write. Native active leases and
    compression guards run on the tip, and the lineage pin (``branch_history_revision``)
    is checked before anything is inserted. The caller validates a canonical user
    boundary and ownership; this door checks the stored role and display membership too.
    """
    from persistence.sqlite._schema import next_title_in_lineage
    from persistence.sqlite.conversation._store.messages import (
        _active_transcript_counts, _check_transcript_write_guards, _clone_message_rows,
        _dedupe_display_generations, _resume_lineage_ids, resolve_resume_session_id,
    )

    holder = store_holder(store)
    tip = resolve_resume_session_id(holder, session_id)
    lineage = _resume_lineage_ids(holder, tip)

    def apply(conn):
        _check_transcript_write_guards(
            holder, conn, tip, None, reject_active_turn_lease=True,
            reject_active_compression_lock=True)
        if lineage_history_digest(conn, lineage) != expected_history_digest:
            raise HistoryControlError("history_changed")
        source = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        display = _dedupe_display_generations(holder, _display_rows(conn, lineage))
        position = next((index for index, row in enumerate(display) if row["id"] == target_message_id), None)
        target = display[position] if position is not None else None
        if source is None or target is None or target["role"] != ("assistant" if after_reply else "user"):
            raise HistoryControlError("target_unavailable")
        cut = position + 1 if after_reply else position
        if not _pairs_whole(display[:cut], display[cut:]):
            raise HistoryControlError("target_unavailable")
        if conn.execute("SELECT 1 FROM sessions WHERE id = ?", (child_session_id,)).fetchone():
            raise HistoryControlError("branch_already_exists")
        # Copy settings/routing explicitly. Lifecycle, counters, read state
        # and cache/session identity belong to the new conversation.
        columns = ("source", "created_source", "model", "system_prompt", "system_prompt_hash",
                   "cwd", "git_repo_root", "git_branch", "profile_name", "transport_profile",
                   "user_id", "chat_type", "origin_json", "display_name")
        copied = {name: source[name] for name in columns if name in source.keys()}
        copied.update(id=child_session_id, parent_session_id=session_id,
                      started_at=time.time(), title=next_title_in_lineage(conn, title),
                      model_config=json.dumps(model_config))
        conn.execute(f"INSERT INTO sessions ({', '.join(copied)}) VALUES "
                     f"({', '.join('?' for _ in copied)})", tuple(copied.values()))
        # One row per clone, in display order: a representative's id need not
        # follow its display position (a live tail copy outranks later rows).
        for row in display[:cut]:
            _clone_message_rows(holder, conn, [int(row["id"])], session_id=child_session_id)
        message_count, tool_count = _active_transcript_counts(conn, child_session_id)
        conn.execute("UPDATE sessions SET message_count = ?, tool_call_count = ? WHERE id = ?",
                     (message_count, tool_count, child_session_id))
        write_history_receipt(conn, operation_receipt)
        return child_session_id
    return holder._execute_write(apply)
