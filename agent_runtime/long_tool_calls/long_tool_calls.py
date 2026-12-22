"""Fork-owned long tool calls: a call that outlives its threshold moves to the background.

Owner ruling 2026-10-18 (``runtime-queue.md`` RT-LONG-TOOL-CALLS-BACKGROUND, design in
``docs/agent-runtime-harness/archive/agent-behaviour-proposals-2026-10-18.md`` §2).

The join, end to end:

1. **Armed only inside a live serve turn.** ``tools/registry.py::dispatch`` asks :func:`armed`;
   it answers yes only when the calling thread is a tool call the serve's live-turn registry
   (``agent_runtime.chat_turn.engine.live_turns``) recorded — so a CLI, gateway or TUI turn never pays a thread.
   :data:`NEVER_PROMOTE` tools are never bracketed (their result must land in-turn, or they own
   their own background door: ``terminal(background=True)``, ``delegate_task``).
2. **The bracket.** :func:`bracket` runs the call on a worker thread (the caller's contextvars
   copied) and waits. Past the threshold — :data:`DECLARED_GRACE_S` for a tool whose registry entry
   says ``long_running``, else :data:`THRESHOLD_S` — or on the operator's "Send to
   background" (:func:`request_promotion`, ``runtime.work.background.promote``), the caller
   returns :func:`running_in_background` — ``{"status": "running_in_background", "handle":
   "bg:<id>"}`` — so the provider gets its one tool_result per tool_use and the turn goes on.
   Nothing is promoted while the session holds a blocking approval prompt. An interrupt of the
   turn while the call is still foreground is forwarded to the worker (cooperative).
3. **Re-entry.** A promoted call's finish puts a :data:`EVENT_TYPE` event on
   ``process_registry.completion_queue``, routed like a background ``terminal``'s completion
   (``mcp_job_wake.routing_for_call``); the fork event table (``agent_runtime/long_tool_calls/fork_completion_events.py``)
   formats it and settles it; the serve drain forges the continuation turn.
4. **Background work.** Every promoted call is a row in ``<background-work home>/tool_calls.json``
   (``running`` -> ``ready`` / ``failed`` / ``cancelled``), read by ``running_work``'s
   ``BackgroundToolCallLane`` as a ``tool_call`` row (``work_id = tool_call:bg:<id>``), gone once
   a drain settles the wake or past its own ``expires_at``. Cancel (``runtime.work.cancel``) sets
   the worker thread's interrupt bit; the wake then carries ``cancelled``.
5. **Lost on restart.** A ``running`` row whose writer died never finishes; the serve boot's
   :func:`sweep_orphaned_rows` re-owns it as ``lost`` and queues a ``tool_call_finished`` wake with
   ``outcome = "lost"``, settled like any finish.
6. **Await semantics.** No turn blocks on a promoted call. The same tool with the same arguments in
   the same session while one runs returns the existing handle (:func:`bracket`'s dedupe).

Receipts are log lines (``long_tool_call_receipt {json}``), never keys on a wire envelope.

Stdlib-only at import: ``tools/registry.py`` imports this at module scope.
"""

from __future__ import annotations

import contextvars
import json
import logging
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from agent_runtime.long_tool_calls.mcp_job_wake import WakeRowStore, redacted, routing_for_call
from agent_runtime.vocabulary import ProcessIdentity, register_process_state, same_process

logger = logging.getLogger(__name__)

EVENT_TYPE = "tool_call_finished"
#: The ruled default (owner 2026-10-18): a call still running at 45 s moves to the background.
THRESHOLD_S = 45.0
#: A tool declared long-running is promoted almost at once; a short grace keeps a quick answer inline.
DECLARED_GRACE_S = 5.0
_POLL_S = 0.2
#: Tools whose result must land in the turn that asked, or that own their own background door.
#: Each name is the tool's REGISTERED name (``armed`` matches by name; a legacy alias is resolved
#: before dispatch); pinned against the registry by ``tests/agent_runtime/long_tool_calls/test_long_tool_calls.py``.
NEVER_PROMOTE = frozenset({
    "clarify",          # the question IS the turn
    "terminal",         # its own door: background=True + notify_on_complete, and the yield seam
    "process_manage",   # manages terminal's background processes; its wait must land in-turn
    "delegate_task",    # its own async door
    "execute_code",     # its sandbox calls tools back into THIS turn
    "todo_list",        # mutates the conversation's plan
    "memory",           # mutates the agent's memory the turn reads next
})
CHECKPOINT_FILENAME = "tool_calls.json"
ROW_RUNNING, ROW_READY, ROW_FAILED, ROW_CANCELLED = "running", "ready", "failed", "cancelled"
#: A promoted call whose writer died before it finished (RT-LONG-CALL-WAKE-LOST-ON-RESTART): the
#: boot sweep re-owns the row and wakes the session with this outcome.
ROW_LOST = "lost"
LOST_RESULT = ("The runtime restarted while this call ran; its result was never produced. "
               "Re-issue the call if you still need it.")
_RESULT_CHARS = 12000
_LABEL_CHARS = 160
#: How long a running row is trusted with no finish (the worker thread is in this process; the
#: reader also proves the writer pid) and how long a finished row lingers unsettled.
_RUNNING_TTL_S = 24 * 3600.0
_FINISHED_TTL_S = 30 * 60.0
_LIVE_TURNS = "agent_runtime.chat_turn.engine.live_turns"

__layer__ = "lanes"


@dataclass
class _Call:
    handle: str
    tool_name: str
    args_key: str
    routing: dict
    turn_id: str
    call_id: str
    label: str
    started_wall: float = field(default_factory=time.time)
    started_mono: float = field(default_factory=time.monotonic)
    worker_tid: Optional[int] = None
    done: threading.Event = field(default_factory=threading.Event)
    promote_requested: threading.Event = field(default_factory=threading.Event)
    promote_reason: str = ""
    result: Any = None
    promoted: bool = False
    cancel_requested: bool = False


#: Bracketed calls (``live``) and the rows of promoted ones, keyed by handle; a row outlives its call until settled.
_STORE = WakeRowStore(EVENT_TYPE, lambda e: str(e.get("handle") or ""),
                      lambda e: format_tool_call_finished(e))
register_process_state(__name__, _STORE.clear, holds=("_STORE",))


# ── arming ────────────────────────────────────────────────────────────────────


def _live_call() -> Optional[tuple[str, str, str]]:
    """``(turn_id, call_id, tool_name)`` when THIS thread runs a live serve turn's tool call."""
    live = sys.modules.get(_LIVE_TURNS)
    if live is None:
        return None
    try:
        return live.call_on_thread(threading.get_ident())
    except Exception:
        return None


def armed(name: str, entry: Any = None) -> bool:
    """Bracket this dispatch? Only a promotable tool, only on a live serve turn's tool thread."""
    if name in NEVER_PROMOTE:
        return False
    return _live_call() is not None


# ── the bracket ───────────────────────────────────────────────────────────────


def bracket(name: str, args: Any, call_kwargs: Mapping[str, Any], run: Callable[[], Any], *, entry: Any = None) -> Any:
    """Run *run* (the inline dispatch) on a worker; return its result, or the background handle."""
    live = _live_call()
    turn_id, call_id = (live[0], live[1]) if live else ("", "")
    routing = _routing(call_kwargs)
    args_key = _args_key(args)
    existing = _running_twin(name, args_key, routing.get("session_key", ""))
    if existing is not None:
        _receipt("deduplicated", existing, reason="same_tool_same_args")
        return running_in_background(existing, reused=True)
    call = _Call(handle=f"bg:{uuid.uuid4().hex[:12]}", tool_name=name, args_key=args_key, routing=routing,
                 turn_id=turn_id, call_id=call_id, label=_call_label(name, args))
    with _STORE.lock:
        _STORE.live[call.handle] = call
    ctx = contextvars.copy_context()
    worker = threading.Thread(target=ctx.run, args=(_work, call, run), name=f"long-tool-{call.handle}", daemon=True)
    worker.start()
    call.worker_tid = worker.ident
    _note_worker(call)
    threshold = DECLARED_GRACE_S if getattr(entry, "long_running", False) else THRESHOLD_S
    return _await(call, threshold)


def _await(call: _Call, threshold: float) -> Any:
    from tools import context as _interrupt

    deadline = call.started_mono + threshold
    forwarded = False
    while True:
        if call.done.wait(_POLL_S):
            return _take_inline(call)
        if not forwarded and _interrupt.is_interrupted():
            # The turn was stopped while the call is still ITS call: stop the worker too.
            forwarded = True
            if call.worker_tid is not None:
                _interrupt.set_interrupt(True, call.worker_tid, reason="turn_interrupted")
        if forwarded:
            continue
        due = call.promote_requested.is_set() or time.monotonic() >= deadline
        if not due or _approval_pending(call.routing):
            continue
        reason = call.promote_reason or ("declared" if threshold == DECLARED_GRACE_S else "threshold")
        with _STORE.lock:
            if call.done.is_set():
                break
            call.promoted = True
            _STORE.rows[call.handle] = _running_row(call)
            _STORE.write_locked(call.routing.get("checkpoint", ""))
        _receipt("promoted", call, reason=reason)
        return running_in_background(call)
    return _take_inline(call)


def _take_inline(call: _Call) -> Any:
    with _STORE.lock:
        _STORE.live.pop(call.handle, None)
    return call.result


def _work(call: _Call, run: Callable[[], Any]) -> None:
    # The worker names itself to the live-turn registry BEFORE the dispatch runs: the starter's
    # own ``_note_worker`` comes after ``start()``, and a worker scheduled first beat with the
    # call still joined to the starter's thread (no MCP progress, no foreground) —
    # FH-CHAT-TOOL-PROGRESS-BUNDLE-LEAK.
    # A thread's number is given again: a Stop that reached the last one with it too late must not end this call.
    _clear_interrupt(threading.get_ident())
    call.worker_tid = threading.get_ident()
    _note_worker(call)
    try:
        result = run()
    except BaseException as exc:  # the dispatch normalizes; this is the last guard
        result = json.dumps({"error": f"Tool execution failed: {type(exc).__name__}: {exc}"})
    with _STORE.lock:
        call.result = result
        call.done.set()
        promoted = call.promoted
        if promoted:
            _STORE.live.pop(call.handle, None)
            outcome = _outcome(call, result)
            row = _STORE.rows.get(call.handle)
            if row is not None:
                wall = time.time()
                row.update(status=outcome, finished_at=wall, elapsed_ms=_elapsed_ms(call),
                           expires_at=wall + _FINISHED_TTL_S)
                _STORE.write_locked(row["checkpoint"])
    _clear_interrupt(call.worker_tid)  # after the call left ``live``, where a Stop finds it
    if promoted:
        event = _STORE.wake(f"tool_call:{call.handle}", call.routing, handle=call.handle, tool=call.tool_name,
                            outcome=_outcome(call, result), elapsed_ms=_elapsed_ms(call),
                            result=_bounded(_result_text(result)))
        _finished_receipt(event)


def _clear_interrupt(tid: Optional[int]) -> None:
    if tid is None:
        return
    try:
        from tools import context as _interrupt
        _interrupt.set_interrupt(False, tid)  # thread idents are reused: never leave the bit behind
    except Exception:
        pass


def running_in_background(call: _Call, *, reused: bool = False) -> str:
    """The synthetic tool result a promoted call returns to the turn."""
    note = ("An identical call is already running in the background; this is its handle. "
            if reused else "This call is still running and has moved to the background. ")
    return json.dumps({
        "status": "running_in_background",
        "handle": call.handle,
        "tool": call.tool_name,
        # The handle names this running CALL: it is not a process session id (``process_manage``
        # cannot poll it) and not a board task id (RT-WORK-WORD-MEANS-TASKS-AND-RUNNING-THINGS).
        "message": note + "Its result will arrive as a new message when it finishes; do not poll "
                          "or call it again. The handle names this running call only: it is not a "
                          "process id and not a task id, so no other tool takes it. Continue with "
                          "anything that does not need its result.",
    })


# ── operator controls (runtime.work.background.promote / runtime.work.cancel) ──


def request_promotion(turn_id: str, call_id: str) -> dict:
    """Send a live foreground call to the background now. Typed answer, never raises."""
    with _STORE.lock:
        call = next((c for c in _STORE.live.values()
                     if c.turn_id == str(turn_id or "") and c.call_id == str(call_id or "")), None)
        if call is None:
            return {"status": "error", "code": "not_promotable",
                    "detail": "no promotable foreground call with that id is running in this process"}
        if call.promoted:
            return {"status": "ok", "outcome": "already_background", "handle": call.handle}
        call.promote_reason = "operator"
        call.promote_requested.set()
    return {"status": "ok", "outcome": "promote_requested", "handle": call.handle}


def promotable_handle(turn_id: str, call_id: str) -> Optional[str]:
    """The handle of a bracketed, still-foreground call (the running card's Send-to-background test)."""
    with _STORE.lock:
        for call in _STORE.live.values():
            if call.turn_id == turn_id and call.call_id == call_id and not call.promoted:
                return call.handle
    return None


def chat_key_of_handle(handle: str) -> str:
    """The session key of the chat whose call ``handle`` runs here; ``""`` for none."""
    with _STORE.lock:
        call = _STORE.live.get(handle)
        return str(call.routing.get("session_key") or "") if call is not None else ""


def cancel(handle: str) -> dict:
    """Cancel a promoted call: the worker's interrupt bit (cooperative). Typed answer, never raises."""
    with _STORE.lock:
        call = _STORE.live.get(str(handle or ""))
        if call is None or not call.promoted:
            return {"status": "error", "code": "not_owned_here", "detail": "no background call with that handle runs here"}
        call.cancel_requested = True
        if call.worker_tid is not None:  # under the lock: the worker leaves ``live`` before it clears its bit
            from tools import context as _interrupt
            _interrupt.set_interrupt(True, call.worker_tid, reason="operator_cancel")
        row = _STORE.rows.get(call.handle)
        if row is not None:
            row["cancel_requested"] = True
            _STORE.write_locked(row["checkpoint"])
    _receipt("cancel_requested", call, reason="operator")
    return {"status": "cancel_requested", "code": "", "handle": call.handle}


# ── the wake ──────────────────────────────────────────────────────────────────


def _outcome(call: _Call, result: Any) -> str:
    if call.cancel_requested:
        return ROW_CANCELLED
    text = _result_text(result)
    try:
        parsed = json.loads(text)
    except ValueError:
        return ROW_READY
    return ROW_FAILED if isinstance(parsed, dict) and parsed.get("error") else ROW_READY


def _result_text(result: Any) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, dict) and isinstance(result.get("content"), list):
        parts = [str(part.get("text") or "") for part in result["content"] if isinstance(part, dict)]
        return "\n".join(p for p in parts if p) or "(non-text result)"
    return str(result)


def _bounded(text: str) -> str:
    return redacted(text[:_RESULT_CHARS] + "… [truncated]" if len(text) > _RESULT_CHARS else text)


def sweep_orphaned_rows(homes: Iterable[Path], *, now: Callable[[], float] = time.time,
                        identity: Callable[[Any, Any], ProcessIdentity] = same_process) -> list[str]:
    """Serve boot: re-own every promoted call whose writer is provably gone, and wake its session.

    For each ``tool_calls.json`` under *homes*: a ``running`` row whose ``(pid, host_start_time)``
    is dead or recycled becomes a :data:`ROW_LOST` row owned by THIS process (so the reader keeps it
    and :func:`note_wake_settled` retires it), and a ``tool_call_finished`` wake with
    ``outcome = "lost"`` is queued. A ``lost`` row of a dead writer (a second restart before its wake
    settled) is re-owned and re-woken — the drains key the event by ``tool_call:<handle>``. An
    unprovable pid (no baseline, unreadable start time) is left alone. A ``running`` row past its own
    ``expires_at`` is left to expire (the reader already shows nothing). Returns the swept handles.
    Never raises per file: an unreadable checkpoint is skipped.
    """
    wall = float(now())
    pid, start = _STORE.writer()
    swept: list[tuple[dict, bool]] = []
    for home in homes:
        path = Path(home) / CHECKPOINT_FILENAME
        try:
            stored = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(stored, list):
            continue
        adopted: list[tuple[dict, bool]] = []
        for entry in stored:
            if not isinstance(entry, dict) or not entry.get("handle"):
                continue
            status = entry.get("status")
            if status not in (ROW_RUNNING, ROW_LOST) or entry.get("pid") == pid:
                continue
            expires = entry.get("expires_at")
            if status == ROW_RUNNING and isinstance(expires, (int, float)) and expires <= wall:
                continue
            if not identity(entry.get("pid"), entry.get("host_start_time")).gone:
                continue
            row = dict(entry)
            if status == ROW_RUNNING:
                started = row.get("started_at")
                elapsed = int(max(0.0, wall - float(started)) * 1000) if isinstance(started, (int, float)) else 0
                row.update(status=ROW_LOST, finished_at=wall, elapsed_ms=elapsed)
            row.update(pid=pid, host_start_time=start, checkpoint=str(path), expires_at=wall + _FINISHED_TTL_S)
            adopted.append((row, status == ROW_LOST))
        if not adopted:
            continue
        with _STORE.lock:
            for row, _again in adopted:
                _STORE.rows.setdefault(str(row["handle"]), row)
            _STORE.write_locked(str(path))
        swept.extend(adopted)
    for row, again in swept:
        logger.info("long_tool_call_receipt %s", json.dumps({
            "event": "lost", "handle": row["handle"], "tool": row.get("tool_name"),
            "session_key": row.get("session_key", ""), "rewoken": again}))
        _finished_receipt(_STORE.wake(f"tool_call:{row['handle']}", row, handle=str(row["handle"]),
                                      tool=str(row.get("tool_name") or "?"), outcome=ROW_LOST,
                                      elapsed_ms=int(row.get("elapsed_ms") or 0), result=LOST_RESULT))
    return [str(row["handle"]) for row, _again in swept]


def _finished_receipt(event: Mapping[str, Any]) -> None:
    logger.info("long_tool_call_receipt %s", json.dumps({
        "event": "finished", "handle": event["handle"], "tool": event["tool"], "outcome": event["outcome"],
        "elapsed_ms": event["elapsed_ms"], "session_key": event["session_key"]}))


def format_tool_call_finished(evt: Mapping[str, Any]) -> str:
    """The ``[IMPORTANT: ...]`` text a drain injects for a ``tool_call_finished`` event."""
    seconds = round((evt.get("elapsed_ms") or 0) / 1000)
    return (f"[IMPORTANT: Background tool call {evt.get('tool', '?')} ({evt.get('handle', '?')}) finished "
            f"({evt.get('outcome') or 'ready'}) after {seconds}s. Its result:\n{evt.get('result') or '(empty)'}]")


#: A drain is done with this wake: retire its background-work row (``WakeRowStore.settle``).
note_wake_settled = _STORE.settle


# ── background-work rows (running_work's BackgroundToolCallLane reads these) ──


def _running_row(call: _Call) -> dict:
    return _STORE.row(
        call.routing, handle=call.handle, tool_name=call.tool_name, label=call.label, status=ROW_RUNNING,
        started_at=call.started_wall, finished_at=None, elapsed_ms=None, cancel_requested=False,
        turn_id=call.turn_id, tool_call_id=call.call_id, expires_at=time.time() + _RUNNING_TTL_S)


# ── helpers ───────────────────────────────────────────────────────────────────


def _routing(call_kwargs: Mapping[str, Any]) -> dict:
    """The caller's routing (read on the CALLER's thread) plus this process's checkpoint path."""
    routing = routing_for_call(call_kwargs)
    try:
        from agent_runtime.install_roots import get_hermes_background_work_home
        routing["checkpoint"] = str(Path(get_hermes_background_work_home()) / CHECKPOINT_FILENAME)
    except Exception:
        routing["checkpoint"] = ""
    return routing


def _approval_pending(routing: Mapping[str, Any]) -> bool:
    session_key = str(routing.get("session_key") or "")
    if not session_key:
        return False
    try:
        from approval.gate import has_blocking_approval
        return bool(has_blocking_approval(session_key))
    except Exception:
        return False


def _args_key(args: Any) -> str:
    try:
        return json.dumps(args, sort_keys=True, default=str)
    except Exception:
        return repr(args)


def _running_twin(name: str, args_key: str, session_key: str) -> Optional[_Call]:
    with _STORE.lock:
        return next((c for c in _STORE.live.values() if c.promoted and not c.done.is_set() and c.tool_name == name
                     and c.args_key == args_key and c.routing.get("session_key", "") == session_key), None)


def _call_label(name: str, args: Any) -> str:
    detail = ""
    if isinstance(args, dict):
        for value in args.values():
            if isinstance(value, str) and value.strip():
                detail = value.strip().splitlines()[0]
                break
    return (f"{name}: {detail}" if detail else name)[:_LABEL_CHARS]


def _elapsed_ms(call: _Call) -> int:
    return int((time.monotonic() - call.started_mono) * 1000)


def _note_worker(call: _Call) -> None:
    """Tell the live-turn registry which thread now executes the call (foreground/MCP progress join)."""
    live = sys.modules.get(_LIVE_TURNS)
    if live is None or call.worker_tid is None:
        return
    try:
        live.set_call_worker(call.turn_id, call.call_id, call.worker_tid)
    except Exception:
        logger.debug("live-turn worker join failed", exc_info=True)


def _receipt(event: str, call: _Call, *, reason: str) -> None:
    logger.info("long_tool_call_receipt %s", json.dumps({
        "event": event, "handle": call.handle, "tool": call.tool_name, "reason": reason,
        "elapsed_ms": _elapsed_ms(call), "turn_id": call.turn_id, "tool_call_id": call.call_id,
        "session_key": call.routing.get("session_key", "")}))
