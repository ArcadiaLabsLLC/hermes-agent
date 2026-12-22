"""Live chat turns in THIS process: who is executing, what tool call is in flight,
and the turn's interrupt seam.

The turn journal is the durable "an agent is thinking" fact and is readable from
anywhere, but it cannot say what the turn is DOING: which tool it is inside, how
long that tool has run, whether the foreground command under it has printed
anything, or how many model calls the turn has made. Only the process executing
the turn knows, so this registry is process-local by construction — the serve
that runs a turn registers it, and a reader in that same process (the snapshot's
running-work projection, the chat stream's heartbeat) asks it. A reader in any
other process finds nothing here and must keep saying "no live progress", which
is the honest durable answer (hermes ``runtime-queue.md`` RW1-RW3).

Writers: ``operator_turn_policy`` registers a turn around its conversation and
feeds the runner's ``run.tool.started`` / ``run.tool.finished`` callbacks in.
Those callbacks fire on the tool's worker thread, so the thread id recorded at
start is the one ``BaseEnvironment.execute`` waits on — the exact join to
:mod:`agent_runtime.chat_tools.foreground_watch`, never a match on command text.

Reads never block a writer for longer than a dict copy, and nothing here signals
a process: :func:`interrupt_tool_call` sets ONE call's thread interrupt bit — the bit the
command's own wait loop reads — and the turn carries on. Ending a turn is the session owner's.
"""

from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Iterator

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

__all__ = [
    "LiveToolCall",
    "LiveTurn",
    "call_on_thread",
    "interrupt_tool_call",
    "lens_turn_scope",
    "live_turn",
    "live_turn_of",
    "live_turn_view",
    "persona_instance_of",
    "set_call_worker",
    "tool_finished",
    "tool_started",
    "turn_of_chat",
]

_FOREGROUND_WATCH = "agent_runtime.chat_tools.foreground_watch"


@dataclass(frozen=True)
class LiveToolCall:
    """One in-flight tool call of a live turn, as of the read that produced it."""

    call_id: str
    tool_name: str
    preview: str
    command: str
    started_at: float
    elapsed_seconds: float
    timeout_seconds: int | None
    #: The foreground command this call is blocked on (``ForegroundCommand``), or
    #: None — a non-terminal tool, a command not yet spawned, or one already gone.
    foreground: Any = None


@dataclass(frozen=True)
class LiveTurn:
    """A live turn: identity, the agent's own counters, and its in-flight calls."""

    turn_id: str
    session_id: str
    persona_instance_id: str
    started_at: float
    api_calls: int | None
    seconds_since_activity: float | None
    tools: tuple[LiveToolCall, ...] = ()
    #: The agent's plan as of the read (its todo store's items, raw), or None when
    #: the agent keeps no store or it cannot be read. ``()`` is an empty plan.
    plan: tuple[dict[str, Any], ...] | None = None
    #: The folder the turn runs in (its run request's ``workdir``), or "" when none was set.
    workdir: str = ""
    #: The marker on the turn's user message (``relay_policy``): who asked; "" for the operator.
    asked_by_marker: str = ""


@dataclass
class _Call:
    call_id: str
    tool_name: str
    preview: str
    command: str
    timeout_seconds: int | None
    tid: int
    started_at: float = field(default_factory=time.time)
    started_mono: float = field(default_factory=time.monotonic)
    #: The thread actually executing the call when a long-call bracket moved it onto a worker
    #: (``agent_runtime/long_tool_calls/long_tool_calls.py``); the foreground join keys on this one.
    exec_tid: int | None = None


@dataclass
class _Turn:
    turn_id: str
    session_id: str
    persona_instance_id: str
    agent: Any
    started_at: float = field(default_factory=time.time)
    calls: dict[str, _Call] = field(default_factory=dict)
    workdir: str = ""
    asked_by_marker: str = ""
    turn_account: tuple[str | None] | None = None
    #: The session owner's own id of the chat this turn runs in ("" for a turn of the serve's engine).
    owner_chat: str = ""


class _LiveTurnRegistry:
    """The live turns of this process, under one lock.

    Process scope because only the process executing a turn can say what it is doing; every entry is
    keyed by turn id, so two conversations' turns never share one.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        #: turn id -> the live turn registered around its conversation.
        self.turns: dict[str, _Turn] = {}

    def reset(self) -> None:
        """Forget every turn, as a fresh import left them."""

        with self.lock:
            self.turns.clear()


_LIVE = _LiveTurnRegistry()
register_process_state(__name__, _LIVE.reset, holds=("_LIVE",))


@contextmanager
def live_turn(
    *, turn_id: str, session_id: str, persona_instance_id: str, agent: Any, request: Any = None,
) -> Iterator[Any]:
    """Register a turn for the duration of its conversation. A blank id is a no-op.

    Yields the registered turn: a turn registered before its agent is built sets ``agent`` on it then.

    ``request`` is the run's request: its ``workdir`` is the folder the card shows and its
    ``persona_chat_user_finish_reason`` the relay marker that says who asked.
    """

    key = str(turn_id or "").strip()
    if not key:
        yield
        return
    turn = _Turn(
        turn_id=key,
        session_id=str(session_id or ""),
        persona_instance_id=str(persona_instance_id or ""),
        agent=agent,
        turn_account=getattr(request, "turn_account", None),
        workdir=str(getattr(request, "workdir", "") or ""),
        asked_by_marker=str(getattr(request, "persona_chat_user_finish_reason", "") or ""),
    )
    with _LIVE.lock:
        _LIVE.turns[key] = turn
    try:
        yield turn
    finally:
        with _LIVE.lock:
            if _LIVE.turns.get(key) is turn:
                del _LIVE.turns[key]


def tool_started(
    turn_id: str | None,
    call_id: Any,
    tool_name: Any,
    *,
    preview: str = "",
    command: str = "",
    timeout_seconds: int | None = None,
) -> None:
    """A tool call began on the CALLING thread. Unknown turn: no-op."""

    key, call = str(turn_id or "").strip(), str(call_id or "").strip()
    if not key or not call:
        return
    record = _Call(
        call_id=call,
        tool_name=str(tool_name or "tool"),
        preview=str(preview or ""),
        command=str(command or ""),
        timeout_seconds=timeout_seconds if isinstance(timeout_seconds, int) else None,
        tid=threading.get_ident(),
    )
    with _LIVE.lock:
        turn = _LIVE.turns.get(key)
        if turn is not None:
            turn.calls[call] = record


def tool_finished(turn_id: str | None, call_id: Any) -> None:
    key, call = str(turn_id or "").strip(), str(call_id or "").strip()
    with _LIVE.lock:
        turn = _LIVE.turns.get(key)
        if turn is not None:
            turn.calls.pop(call, None)


def call_on_thread(tid: int) -> tuple[str, str, str] | None:
    """``(turn_id, call_id, tool_name)`` of the live call that STARTED on thread *tid*, else None.

    The long-call bracket's arming test: only a serve turn's own tool thread answers."""

    with _LIVE.lock:
        for turn in _LIVE.turns.values():
            for call in turn.calls.values():
                if call.tid == tid:
                    return turn.turn_id, call.call_id, call.tool_name
    return None


def set_call_worker(turn_id: str | None, call_id: Any, tid: int) -> None:
    """The long-call bracket moved this call onto worker thread *tid*. Unknown call: no-op."""

    with _LIVE.lock:
        turn = _LIVE.turns.get(str(turn_id or "").strip())
        call = turn.calls.get(str(call_id or "").strip()) if turn is not None else None
        if call is not None:
            call.exec_tid = tid


def lens_turn_scope() -> tuple[str | None] | None:
    """The verified sender of exactly this live agent turn, never a tool argument or a cached actor."""
    from agent_runtime.vocabulary import current_persona_turn_agent, current_turn_origin

    agent, origin = current_persona_turn_agent(), current_turn_origin()
    if agent is None or not origin or not origin["chat_session_id"]:
        return None
    # The context captured both ids when this call began. A cached agent may now
    # be running a different account's turn while an old tool thread winds down.
    with _LIVE.lock:
        turn = _LIVE.turns.get(origin["turn_id"])
        if turn is None or turn.agent is not agent or turn.session_id != origin["chat_session_id"]:
            return None
        return turn.turn_account


def turn_of_chat(turn_id: str, chat: str) -> bool:
    """Whether the session owner's turn ``turn_id``, live here, runs in the chat ``chat`` of its own ids."""

    # MUTATION: answer whether the turn runs at all and a call that names its own chat stops another chat's command.
    with _LIVE.lock:
        turn = _LIVE.turns.get(turn_id)
        return turn is not None and bool(chat) and turn.owner_chat == chat


def persona_instance_of(agent: Any) -> str | None:
    """The persona instance of the live turn running ``agent``, else None."""

    with _LIVE.lock:
        return next((turn.persona_instance_id for turn in _LIVE.turns.values()
                     if turn.agent is agent and turn.persona_instance_id), None)


def _activity(agent: Any) -> tuple[int | None, float | None]:
    """``(api_calls, seconds_since_activity)`` off the agent's own summary, else Nones."""

    reader = getattr(agent, "get_activity_summary", None)
    if not callable(reader):
        return None, None
    try:
        summary = reader()
    except Exception:
        return None, None
    if not isinstance(summary, dict):
        return None, None
    calls = summary.get("api_call_count")
    quiet = summary.get("seconds_since_activity")
    return (
        int(calls) if isinstance(calls, int) and not isinstance(calls, bool) else None,
        float(quiet) if isinstance(quiet, (int, float)) and not isinstance(quiet, bool) else None,
    )


def todo_items_of(agent: Any) -> tuple[dict[str, Any], ...] | None:
    """The agent's todo items off its own store (``AIAgent._todo_store``), else None.

    ``TodoStore.read`` returns copies, so the reader never holds the writer's dicts."""

    reader = getattr(getattr(agent, "_todo_store", None), "read", None)
    if not callable(reader):
        return None
    try:
        items = reader()
    except Exception:
        return None
    if not isinstance(items, list):
        return None
    return tuple(item for item in items if isinstance(item, dict))


def _foreground_by_tid() -> dict[int, Any]:
    watch = sys.modules.get(_FOREGROUND_WATCH)
    if watch is None:
        return {}
    try:
        commands = watch.snapshot()
    except Exception:
        return {}
    by_tid: dict[int, Any] = {}
    for command in commands:
        if command.owner_tid is not None:
            by_tid.setdefault(command.owner_tid, command)
    return by_tid


def live_turn_view(turn_id: str | None) -> LiveTurn | None:
    """The live view of ``turn_id``, or None when this process is not executing it."""

    key = str(turn_id or "").strip()
    with _LIVE.lock:
        turn = _LIVE.turns.get(key)
        if turn is None:
            return None
        calls = sorted(turn.calls.values(), key=lambda item: item.started_mono)
    now = time.monotonic()
    foreground = _foreground_by_tid() if calls else {}
    api_calls, quiet = _activity(turn.agent)
    return LiveTurn(
        turn_id=turn.turn_id,
        session_id=turn.session_id,
        persona_instance_id=turn.persona_instance_id,
        started_at=turn.started_at,
        api_calls=api_calls,
        seconds_since_activity=quiet,
        plan=todo_items_of(turn.agent),
        workdir=turn.workdir,
        asked_by_marker=turn.asked_by_marker,
        tools=tuple(
            LiveToolCall(
                call_id=call.call_id,
                tool_name=call.tool_name,
                preview=call.preview,
                command=call.command,
                started_at=call.started_at,
                elapsed_seconds=round(max(0.0, now - call.started_mono), 1),
                timeout_seconds=call.timeout_seconds,
                foreground=foreground.get(call.exec_tid or call.tid),
            )
            for call in calls
        ),
    )


def live_turn_of(raw: dict[str, Any]) -> LiveTurn:
    """The view another process read (:func:`live_turn_view`) and sent as plain data (``dataclasses.asdict``)."""

    def call(tool: dict[str, Any]) -> LiveToolCall:
        return LiveToolCall(**{**tool, "foreground": tool["foreground"] and SimpleNamespace(**tool["foreground"])})

    return LiveTurn(**{**raw, "tools": tuple(call(tool) for tool in raw["tools"])})


def interrupt_tool_call(turn_id: str | None, call_id: Any, *, reason: str) -> bool:
    """Stop ONE in-flight tool call of a live turn; the turn itself carries on. False when not live here.

    The interrupt bit goes to the thread executing the call only (the long-call worker when a
    bracket moved it, else the tool thread) — never ``agent.interrupt()``, which ends the turn.
    A foreground command sees the bit in its wait loop and is killed (rc 130,
    ``[Command interrupted]``); that is the tool result the model reads, and it replies on.
    Set under the registry lock, so a call that already finished is never signalled.
    """

    from tools import context as _interrupt

    with _LIVE.lock:
        turn = _LIVE.turns.get(str(turn_id or "").strip())
        call = turn.calls.get(str(call_id or "").strip()) if turn is not None else None
        if call is None:
            return False
        _interrupt.set_interrupt(True, call.exec_tid or call.tid, reason=reason)
    return True

