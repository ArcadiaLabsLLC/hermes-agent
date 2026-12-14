"""Lens ACTION receipts: one row per mutating tool call an ``act`` turn tried (design
``planned/lens-act-and-safe-investigate.md`` §4, row ``RT-LENS-ACT-LEVEL``).

A row is ``{action_id, episode_id, monitor_id, turn_id, tool, arguments_digest, verdict, decided_by,
result, why, undoable, undo_handle, arguments, created_ms, finished_ms}``:

* ``verdict`` — the rules check's ``approve | deny | escalate``, or null when no check ran (the call
  went straight to the owner: not listed, cannot be undone, or untrusted free text in the Episode);
* ``decided_by`` — ``rules`` when the check decided it; ``owner`` for a proposal (the owner answers it);
* ``result`` — ``running`` (allowed, the tool is executing), ``ran``, ``failed``, ``refused`` (the rules
  denied it; the model was told) or ``proposed`` (sent to the owner; the turn carried on without it);
* ``arguments`` — kept only on a proposal (the owner reads what they would approve), at most
  :data:`MAXIMUM_PROPOSAL_ARGUMENT_BYTES`, else null; every row keeps the digest;
* ``undo_handle`` — ``{kind: file, path, existed}`` when Lens holds the file's before image (``undo.py``,
  ``RT-LENS-UNDO-ACTION``), else null; ``undone_by`` — the undo receipt's ``action_id`` once undone;
* ``after_digest`` (stored, never on the wire) — the sha256 of the file a ``ran`` write left, taken when
  the call finished (``act.ActTurn.finish``): a later read of that file, still hashing to it, is the
  monitor's own text (:func:`own_text_digest`, row ``RT-LENS-ACT-CANNOT-OVERWRITE-AN-UNREAD-FILE``);
* a proposal's answer (row ``RT-LENS-PROPOSAL-APPROVE-DENY``, design §4, decision 5): ``result`` moves
  ``proposed`` -> ``approved`` | ``denied`` (the owner, ``answered_ms``) or ``expired`` (unanswered for
  :data:`PROPOSAL_TTL_MS`); ``expires_ms`` says when. An approval owes ONE follow-up turn in the Episode's
  chat with that call pre-admitted; ``follow_up_turn_id`` is set when the door claims it (once).

Named apart from ``store_proposals.py`` (the money ``best_of`` proposal evidence), which this is not.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from enum import Enum
from typing import Any

from .store import LensStore
from .store_values import IN_WORKSPACE
from .store_scope import workspace_param
from .wire_value import bounded_int, canonical_digest, checked_object, digest_value, enum_value, opaque_id, optional

__layer__ = "stores"

#: A proposal's stored arguments; past it only the digest is kept.
MAXIMUM_PROPOSAL_ARGUMENT_BYTES = 64 * 1024
MAXIMUM_ACTIONS_PAGE = 256
#: An unanswered proposal expires a day after it was made (owner decision 5: a stale "bid now" is worse).
PROPOSAL_TTL_MS = 24 * 60 * 60 * 1000

_TABLES = """
CREATE TABLE IF NOT EXISTS lens_actions (
  action_id TEXT PRIMARY KEY, episode_id TEXT NOT NULL, monitor_id TEXT NOT NULL, turn_id TEXT NOT NULL,
  tool_call_id TEXT, tool TEXT NOT NULL, arguments_digest TEXT NOT NULL, arguments TEXT, verdict TEXT,
  decided_by TEXT, result TEXT NOT NULL, why TEXT, undoable INTEGER NOT NULL, undo_handle TEXT,
  created_ms INTEGER NOT NULL, finished_ms INTEGER, answered_ms INTEGER, follow_up_turn_id TEXT, undone_by TEXT,
  after_digest TEXT);
CREATE INDEX IF NOT EXISTS lens_actions_by_result ON lens_actions (result, created_ms);
CREATE INDEX IF NOT EXISTS lens_actions_by_episode ON lens_actions (episode_id, created_ms);
CREATE INDEX IF NOT EXISTS lens_actions_by_monitor ON lens_actions (monitor_id, created_ms);
"""
_COLUMNS = ("action_id", "episode_id", "monitor_id", "turn_id", "tool_call_id", "tool", "arguments_digest",
            "arguments", "verdict", "decided_by", "result", "why", "undoable", "undo_handle", "created_ms",
            "finished_ms", "answered_ms", "follow_up_turn_id", "undone_by", "after_digest")


class ActionFilter(str, Enum):
    ALL = "all"
    PENDING = "pending_proposals"
    HISTORY = "proposal_history"


class ActionResult:
    RUNNING = "running"
    RAN = "ran"
    FAILED = "failed"
    REFUSED = "refused"
    PROPOSED = "proposed"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"


#: The results a proposal row moves through (every other row is an action the turn took or was refused).
PROPOSAL_RESULTS = frozenset({ActionResult.PROPOSED, ActionResult.APPROVED, ActionResult.DENIED,
                              ActionResult.EXPIRED})


def add_action_tables(conn: sqlite3.Connection) -> None:
    """The action-receipt table, on every store open (``LensStore._db``)."""

    conn.executescript(_TABLES)
    from .undo import add_undo_tables

    add_undo_tables(conn)


def arguments_digest(arguments: Any) -> str:
    try:
        return canonical_digest(arguments)
    except Exception:  # a value canonical JSON refuses (a float NaN, an object): digest its plain JSON
        import hashlib

        return hashlib.sha256(json.dumps(arguments, sort_keys=True, default=str).encode()).hexdigest()


def new_action_id() -> str:
    return f"lens-action-{secrets.token_hex(8)}"


def record_action(store: LensStore, *, episode_id: str, monitor_id: str, turn_id: str, tool: str, arguments: Any,
                  verdict: str | None, decided_by: str | None, result: str, why: str | None, undoable: bool,
                  created_ms: int, tool_call_id: str | None = None,
                  undo_handle: dict[str, Any] | None = None) -> dict[str, Any]:
    store.principal.require_operator()
    kept = None
    if result == ActionResult.PROPOSED:
        text = json.dumps(arguments, sort_keys=True, default=str)
        kept = text if len(text.encode("utf-8")) <= MAXIMUM_PROPOSAL_ARGUMENT_BYTES else None
    settled = result != ActionResult.RUNNING
    row = (new_action_id(), episode_id, monitor_id, turn_id, tool_call_id, tool,
           arguments_digest(arguments), kept, verdict, decided_by, result, why, 1 if undoable else 0,
           None if undo_handle is None else json.dumps(undo_handle, sort_keys=True),
           int(created_ms), int(created_ms) if settled else None, None, None, None, None)
    with store.connection() as conn:
        conn.execute(f"INSERT INTO lens_actions ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' * len(_COLUMNS))})",
                     row)
    return _json(row)


def finish_action(store: LensStore, action_id: str, *, result: str, finished_ms: int) -> None:
    """A running (allowed) call's end: ``ran`` or ``failed``."""

    store.principal.require_operator()
    with store.connection() as conn:
        conn.execute("UPDATE lens_actions SET result = ?, finished_ms = ? WHERE action_id = ? AND result = ?",
                     (result, int(finished_ms), action_id, ActionResult.RUNNING))


def set_after_digest(store: LensStore, action_id: str, digest: str) -> None:
    """The bytes a ``ran`` file write left on disk (sha256), kept on its receipt."""

    store.principal.require_operator()
    with store.connection() as conn:
        conn.execute("UPDATE lens_actions SET after_digest = ? WHERE action_id = ? AND result = ?",
                     (digest, action_id, ActionResult.RAN))


def own_text_digest(store: LensStore, *, monitor_id: str, path: str) -> str | None:
    """What ``path`` hashes to if its text is still ``monitor_id``'s own, else None.

    The LAST Lens file write of ``path`` (any monitor) decides: it must be this monitor's, ``ran``, not
    undone, with its after digest kept. An outside edit since is caught by the caller comparing the file's
    hash now; another monitor's later write, an undo or a failed write here answers None.
    """

    store.principal.require_operator()
    if not store.exists():
        return None
    with store.connection() as conn:
        row = conn.execute(
            "SELECT a.monitor_id, a.result, a.undone_by, a.after_digest FROM lens_actions a "
            "JOIN lens_action_undo u ON u.action_id = a.action_id WHERE u.path = ? AND a.result IN (?, ?) "
            "ORDER BY COALESCE(a.finished_ms, a.created_ms) DESC, a.rowid DESC LIMIT 1",
            (path, ActionResult.RAN, ActionResult.RUNNING)).fetchone()
    if row is None or row[0] != monitor_id or row[1] != ActionResult.RAN or row[2] is not None:
        return None
    return row[3]


# Shared by the list verdict, pending selection and the conditional answer write.
_OPEN_PROPOSAL = "result = 'proposed' AND created_ms > ?"


def action_page(store: LensStore, params: dict) -> dict[str, Any]:
    """Newest matching receipts first. The last returned action anchors the next page even
    if its proposal has since settled or newer receipts have arrived at the same timestamp."""
    m = checked_object(params, (), {"episode_id", "monitor_id", "workspace_id", "limit", "filter", "cursor"})
    selection = enum_value(m.get("filter", "all"), ActionFilter)
    limit = bounded_int(m.get("limit", 32), minimum=1, maximum=MAXIMUM_ACTIONS_PAGE)
    cursor = optional(m.get("cursor"), opaque_id)
    visible, owners = store.principal.predicate("monitor_id")
    where, args = [visible], list(owners)
    for clause, value in (("episode_id = ?", optional(m.get("episode_id"), digest_value)),
                          ("monitor_id = ?", optional(m.get("monitor_id"), opaque_id)),
                          (IN_WORKSPACE, workspace_param(m))):
        if value is not None:
            where.append(clause)
            args.append(value)
    cutoff = wall_ms() - PROPOSAL_TTL_MS
    if selection is ActionFilter.PENDING:
        where.append(_OPEN_PROPOSAL)
        args.append(cutoff)
    elif selection is ActionFilter.HISTORY:
        where.append(f"result IN ({', '.join('?' for _ in PROPOSAL_RESULTS)})")
        args.extend(PROPOSAL_RESULTS)
    if cursor is not None:
        # A foreign cursor must behave like an unknown one, even between two visible rows.
        where.append("(created_ms, rowid) < (SELECT created_ms, rowid FROM lens_actions "
                     f"WHERE action_id = ? AND {visible})")
        args.extend((cursor, *owners))
    clause = f" WHERE {' AND '.join(where)}"
    rows = []
    if store.exists():
        with store.connection() as conn:
            rows = conn.execute(f"SELECT {', '.join(_COLUMNS)}, ({_OPEN_PROPOSAL}) FROM lens_actions{clause} "
                                "ORDER BY created_ms DESC, rowid DESC LIMIT ?", (cutoff, *args, limit + 1)).fetchall()
    page = []
    for row in rows[:limit]:
        item = _json(row[:-1])
        if item["result"] in PROPOSAL_RESULTS:
            item["answerable"] = bool(row[-1])
        page.append(item)
    return {"actions": page, "next_cursor": page[-1]["action_id"] if len(rows) > limit else None}


def action(store: LensStore, action_id: str, *, conn: sqlite3.Connection | None = None) -> dict[str, Any] | None:
    """Look up an admitted action. Writers supply their claiming transaction."""
    if conn is None:
        if not store.exists():
            return None
        with store.connection() as opened:
            return action(store, action_id, conn=opened)
    visible, owners = store.principal.predicate("monitor_id")
    row = conn.execute(f"SELECT {', '.join(_COLUMNS)} FROM lens_actions WHERE action_id = ? AND {visible}",
                       (action_id, *owners)).fetchone()
    return None if row is None else _json(row)


def wall_ms() -> int:
    """Now, for the owner's answer (``runtime.lens.proposal.answer``); a seam tests move."""

    from datetime import UTC, datetime

    from .store_values import to_ms

    return to_ms(datetime.now(UTC))


def answer_proposal(store: LensStore, action_id: str, *, approve: bool, now_ms: int) -> dict[str, Any]:
    """The owner's answer: ``approved`` or ``denied``, once, while the proposal is open."""

    from .store_values import LensStoreError, StoreRefusal

    result = ActionResult.APPROVED if approve else ActionResult.DENIED
    with store.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        found = action(store, action_id, conn=conn)
        if found is None or found["result"] not in PROPOSAL_RESULTS:
            raise LensStoreError(StoreRefusal.PROPOSAL_NOT_FOUND)
        changed = conn.execute("UPDATE lens_actions SET result = ?, answered_ms = ?, finished_ms = ? "
                               f"WHERE action_id = ? AND monitor_id = ? AND {_OPEN_PROPOSAL}",
                               (result, int(now_ms), int(now_ms), action_id, found["monitor_id"],
                                now_ms - PROPOSAL_TTL_MS)).rowcount
    if not changed:
        raise LensStoreError(StoreRefusal.PROPOSAL_SETTLED)
    store.announce_change("action", found["monitor_id"])
    return action(store, action_id)


def expire_proposals(store: LensStore, now_ms: int) -> int:
    """Every proposal unanswered for :data:`PROPOSAL_TTL_MS` becomes ``expired``; how many did."""

    store.principal.require_operator()
    if not store.exists():
        return 0
    with store.connection() as conn:
        return conn.execute("UPDATE lens_actions SET result = ?, finished_ms = ? WHERE result = ? AND created_ms <= ?",
                            (ActionResult.EXPIRED, int(now_ms), ActionResult.PROPOSED,
                             int(now_ms) - PROPOSAL_TTL_MS)).rowcount


def follow_up_turn_id(episode_id: str, action_id: str) -> str:
    """The follow-up turn's client message id: the Episode's own, plus the approved proposal."""

    from .provenance import lens_client_message_id

    return f"{lens_client_message_id(episode_id)}:approved:{action_id}"


def claim_follow_ups(store: LensStore) -> list[dict[str, Any]]:
    """The approved proposals still owed their follow-up turn, each claimed once (``follow_up_turn_id``)."""

    store.principal.require_operator()
    if not store.exists():
        return []
    claimed = []
    with store.connection() as conn:
        ids = conn.execute("SELECT action_id, episode_id FROM lens_actions WHERE result = ? AND "
                           "follow_up_turn_id IS NULL ORDER BY answered_ms", (ActionResult.APPROVED,)).fetchall()
        for action_id, episode_id in ids:
            turn_id = follow_up_turn_id(episode_id, action_id)
            if conn.execute("UPDATE lens_actions SET follow_up_turn_id = ? WHERE action_id = ? AND "
                            "follow_up_turn_id IS NULL", (turn_id, action_id)).rowcount:
                claimed.append(action_id)
    return [row for row in (action(store, action_id) for action_id in claimed) if row is not None]


def _json(row: tuple[Any, ...]) -> dict[str, Any]:
    out = dict(zip(_COLUMNS, row))
    out["undoable"] = bool(out["undoable"])
    out["expires_ms"] = (out["created_ms"] + PROPOSAL_TTL_MS) if out["result"] == ActionResult.PROPOSED else None
    out["arguments"] = None if out["arguments"] is None else json.loads(out["arguments"])
    out["undo_handle"] = None if out["undo_handle"] is None else json.loads(out["undo_handle"])
    out.pop("tool_call_id")
    out.pop("after_digest")  # a stored fact for the taint test, not part of the receipt's wire shape
    return out
