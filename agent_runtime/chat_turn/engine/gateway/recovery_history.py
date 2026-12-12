"""Bounded delivery of the native display projection, without a second history store."""
from __future__ import annotations
__layer__ = "stores"

import json
from contextlib import contextmanager
from contextvars import ContextVar

from agent_runtime.chat_turn.engine.gateway.recovery_history_delivery import HistoryDeliveries
from agent_runtime.history_controls import display_history_through

_CHUNK_CHARS = 16384
_PAGE_BYTES = 256 * 1024
_deliveries = HistoryDeliveries()


def _matches(session, position):
    return (not session.get("_closing") and position["session_key"] == session.get("session_key")
            and position["version"] == int(session.get("history_version", 0)))


def history_page(server, session, params):
    position = params["position"]
    index, offset = params.get("message_index", 0), params.get("offset", 0)
    reset = {"chunks": [], "message_index": index, "offset": offset, "more": False, "reset": True}
    with session["history_lock"]:
        if not _matches(session, position):
            discard_history(session)
            return reset
        owner = session.setdefault("_history_delivery_owner", object())
    key = (owner, position["session_key"], position["version"], position["through_row"])
    try:
        result = _deliveries.read(key, lambda: _project_history(server, session, position),
            lambda delivery: _history_chunks(delivery, index, offset))
    except OSError:
        raise RuntimeError("History is unavailable") from None
    with session["history_lock"]:
        if not _matches(session, position):
            discard_history(session)
            return reset
    return result


#: The in-process worker serving this request (``conversations.in_process_peer``), as its generation.
_WORKER_GENERATION: ContextVar[str | None] = ContextVar("hermes_in_process_worker_generation", default=None)


@contextmanager
def serving_worker(generation: str):
    """Bind the in-process worker that serves the requests in this context."""

    token = _WORKER_GENERATION.set(str(generation))
    try:
        yield
    finally:
        _WORKER_GENERATION.reset(token)


def _epoch(process_epoch: str) -> str:
    """The replay epoch a client holds: the process's, and in process the serving worker's too.

    Upstream's epoch names one server process's seq numbering. A worker child had one process per life,
    so a closed and reopened conversation came back under a new epoch and the client reset its
    watermarks. In process the server outlives its workers: a retired worker forgets its sessions' replay
    rings, so the epoch must change with the worker or a client keeps a watermark into a ring that is
    gone (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT).
    """

    generation = _WORKER_GENERATION.get()
    return process_epoch if generation is None else f"{process_epoch}.{generation}"


def checkpoint(sid: str, last_seen: int, *, include_events: bool = True) -> dict:
    """Read one replay position and page under the same lock."""
    from tui_gateway import event_replay as replay  # private ring state; no upstream door yet (lane H)
    with replay._replay_lock:
        snapshots = [(seq, payload) for seq, payload, _ in replay._replay_buffers.get(sid, ())
                     if seq > last_seen] if include_events else []
        position = {"latest_seq": replay._replay_next_seq.get(sid, 0), "epoch": _epoch(replay._REPLAY_EPOCH),
                    "truncated": last_seen < replay._replay_evicted_through.get(sid, 0)}
    return {"events": [replay._thaw_params(payload, seq) for seq, payload in snapshots], **position}


def discard_history(session):
    _deliveries.discard(session.get("_history_delivery_owner"))


def prune_history():
    _deliveries.prune()


def _project_history(server, session, position):
    with server._session_db(session) as db:
        if db is None:
            raise RuntimeError("History is unavailable")
        history = display_history_through(db, position["session_key"], position["through_row"])
    return server._history_to_messages(history, profile_home=session.get("profile_home"))


def _history_chunks(messages, index, offset):
    chunks, size = [], 0
    if index < 0 or offset < 0 or index > messages.count or (index == messages.count and offset):
        raise ValueError("Invalid history position")
    while index < messages.count and size < _PAGE_BYTES:
        text, complete = messages.chunk(index, offset, _CHUNK_CHARS)
        chunk = {"index": index, "offset": offset, "data": text, "complete": complete}
        chunks.append(chunk)
        size += len(json.dumps(chunk, ensure_ascii=True))
        offset += len(text)
        if complete:
            index, offset = index + 1, 0
    return {"chunks": chunks, "message_index": index, "offset": offset, "more": index < messages.count}
